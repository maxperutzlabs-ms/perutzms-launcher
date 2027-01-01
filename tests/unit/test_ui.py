"""Unit tests for the strip window, with fake installed tools."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from perutzms_launcher import HELP_URL, ISSUES_URL, PRIVATE_REPOSITORIES_URL, REPORT_URL, TITLE, __version__, strip
from perutzms_launcher.changelog import CHANGELOG_ADDRESS, RELEASES_URL
from perutzms_launcher.configuration import DownloadedConfiguration, accepted_default_configuration_path
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import Source, find_address_problem
from perutzms_launcher.errors import (
    TRY_AGAIN,
    AutostartError,
    DefaultConfigurationError,
    LaunchError,
    UvError,
    UvNotFoundError,
    UvTimeoutError,
)
from perutzms_launcher.git import DOWNLOAD_URL
from perutzms_launcher.installed import GitRequirement, InstalledTool, InstalledTools
from perutzms_launcher.launch import LaunchedApplication
from perutzms_launcher.merge import ChangeKind, ConfigurationChanges, ToolChange
from perutzms_launcher.reconcile import PackageStatus
from perutzms_launcher.settings import (
    DEFAULT_CONFIGURATION_ADDRESS,
    Behaviour,
    IconSize,
    Placement,
    Settings,
    load_settings,
    save_settings,
)
from perutzms_launcher.start import STARTUP_FAILED_EXIT_CODE
from perutzms_launcher.strip import Action, Badge
from perutzms_launcher.tool_icons import icon_path
from perutzms_launcher.updates import PackageUpdate, UpdateCheck
from perutzms_launcher.uv import INSTALL_URL, UvProblem

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from perutzms_launcher.ui import app as app_module
from perutzms_launcher.ui import icons as icons_module
from perutzms_launcher.ui import window as window_module
from perutzms_launcher.ui.application_button import Activity
from perutzms_launcher.ui.card import CardRow
from perutzms_launcher.ui.colors import DARK, LIGHT
from perutzms_launcher.ui.icons import (
    ICON_SIZE,
    LARGE_ICON_SIZE,
    SMALL_ICON_SIZE,
    application_icon,
    initials_picture,
    launcher_icon,
)
from perutzms_launcher.ui.menu_header import MenuHeader
from perutzms_launcher.ui.messages import (
    ask,
    ask_about_changes,
    install_excepthook,
    open_web_page,
    report_unexpected_error,
    show_message,
)
from perutzms_launcher.ui.window import StripWindow
from perutzms_launcher.ui.worker import run_in_background
from PySide6 import QtCore, QtGui, QtTest, QtWidgets

UV_PROBLEM = UvNotFoundError("uv is missing")
UV_TIMEOUT = UvTimeoutError("uv timed out", command=["uv"], returncode=None, stdout="", stderr="")


def tool(name: str, extras: tuple[str, ...] = (), version: str = "1.0") -> InstalledTool:
    return InstalledTool(
        name=name,
        version=version,
        requirement=None,
        extras=extras,
        directory=Path("tools") / name,
        executables={},
    )


def image(icon) -> object:
    return icon.pixmap(ICON_SIZE, ICON_SIZE).toImage()


def drawn(name: str, badge: Badge | None, *, pale: bool = False) -> object:
    return image(application_icon(initials_picture(name), badge, pale=pale))


def wait_until(application, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "Timed out waiting for the UI."
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


def fire_hide_timer(window: StripWindow) -> None:
    """Fire the strip's running auto-hide timer now.

    Tests that use it set long auto-hide delays and fire the timer only after the
    window has been activated: the platform activates a shown window late, and an
    activation after the strip collapsed expands it again.
    """
    assert window._hide_timer.isActive()
    window._hide_timer.timeout.emit()


@pytest.fixture
def manual_hide_timer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(window_module, "_AUTO_HIDE_START_DELAY", 60_000)
    monkeypatch.setattr(window_module, "_AUTO_HIDE_DELAY", 50_000)


@pytest.fixture(scope="module")
def qt_application():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def fake_installed(monkeypatch: pytest.MonkeyPatch):
    def install(*tools: InstalledTool, broken: tuple[str, ...] = (), error: Exception | None = None) -> None:
        def read_installed_tools() -> InstalledTools:
            if error is not None:
                raise error
            return InstalledTools(tools={t.name: t for t in tools}, broken=broken)

        monkeypatch.setattr("perutzms_launcher.strip.read_installed_tools", read_installed_tools)

    return install


@pytest.fixture(autouse=True)
def fake_update(monkeypatch: pytest.MonkeyPatch):
    """Replace the check for updates; by default it finds none.

    The outcome takes the fields of `UpdateCheck`, and `wait`, an event the
    check waits for. The calls are the IDs of the packages checked; each check
    sets "address" and "cooldowns" in the outcome to its other arguments.
    """
    calls: list[list[str]] = []
    outcome: dict[str, object] = {}

    def check_for_updates(
        statuses: tuple[PackageStatus, ...], configuration_address: str, cooldowns: Cooldowns
    ) -> UpdateCheck:
        calls.append([status.package.id for status in statuses])
        outcome["address"] = configuration_address
        outcome["cooldowns"] = cooldowns
        if "wait" in outcome:
            outcome["wait"].wait(5)
        return UpdateCheck(
            updates=outcome.get("updates", {}),
            failed=outcome.get("failed", ()),
            launcher=outcome.get("launcher"),
            launcher_failed=outcome.get("launcher_failed", False),
            configuration=outcome.get("configuration"),
            configuration_failed=outcome.get("configuration_failed", False),
        )

    monkeypatch.setattr("perutzms_launcher.ui.window.check_for_updates", check_for_updates)
    return calls, outcome


@pytest.fixture(autouse=True)
def icon_downloads(monkeypatch: pytest.MonkeyPatch):
    """Replace the download of the icons, which runs after each check for updates.

    The calls are the names of the applications whose icons are downloaded. The outcome takes `wait`, an event the
    download waits for, and `error`, the exception to raise.
    """
    calls: list[list[str]] = []
    outcome: dict[str, object] = {}

    def download_icons(applications) -> bool:
        calls.append([application.name for application in applications])
        if "wait" in outcome:
            outcome["wait"].wait(5)
        if "error" in outcome:
            raise outcome["error"]
        return True

    monkeypatch.setattr(window_module, "download_icons", download_icons)
    return calls, outcome


@pytest.fixture
def window(qt_application, monkeypatch: pytest.MonkeyPatch) -> Iterator[StripWindow]:
    window = StripWindow()
    yield window
    window.settings_window.close()
    for dialog in window.findChildren(QtWidgets.QDialog):
        dialog.close()
    # Undo patches of the window first: undoing them after the delete crashes.
    monkeypatch.undo()
    shiboken6.delete(window)


@pytest.fixture
def refreshed(qt_application, window: StripWindow) -> Callable[[], StripWindow]:
    def refresh() -> StripWindow:
        window.refresh()
        assert not window.refresh_action.isEnabled()
        wait_until(qt_application, window.refresh_action.isEnabled)
        return window

    return refresh


def message_texts(window: StripWindow) -> list[str]:
    return [dialog_text(dialog) for dialog in window.findChildren(QtWidgets.QDialog) if dialog.isVisible()]


def dialog_text(dialog: QtWidgets.QDialog) -> str:
    texts = [label.text() for label in dialog.findChildren(QtWidgets.QLabel)]
    texts += [listing.toPlainText() for listing in dialog.findChildren(QtWidgets.QTextEdit)]
    return "\n".join(texts)


def is_filled(button: QtWidgets.QPushButton) -> bool:
    option = QtWidgets.QStyleOptionButton()
    button.initStyleOption(option)
    return bool(option.state & QtWidgets.QStyle.StateFlag.State_On)


def dialog_buttons(dialog: QtWidgets.QDialog) -> dict[str, QtWidgets.QPushButton]:
    return {button.text(): button for button in dialog.findChild(QtWidgets.QDialogButtonBox).buttons()}


def question(window: StripWindow) -> QtWidgets.QDialog:
    [dialog] = [dialog for dialog in window.findChildren(QtWidgets.QDialog) if dialog.isVisible()]
    return dialog


def page_text(widget: QtWidgets.QWidget) -> str:
    return "\n".join(label.text() for label in widget.findChildren(QtWidgets.QLabel) if not label.isHidden())


def open_page(window: StripWindow, page: QtWidgets.QWidget) -> None:
    window.settings_action.trigger()
    pages = window.settings_window.findChild(QtWidgets.QListWidget)
    [item] = pages.findItems(page.title, QtCore.Qt.MatchFlag.MatchExactly)
    pages.setCurrentItem(item)
    assert page.isVisible()


def operation_button(dialog: QtWidgets.QDialog, text: str) -> QtWidgets.QPushButton | None:
    footer = dialog_buttons(dialog).values()
    buttons = [b for b in dialog.findChildren(QtWidgets.QPushButton) if b not in footer and b.isVisible()]
    return next((button for button in buttons if button.text() == text), None)


def answer(dialog: QtWidgets.QDialog, text: str) -> None:
    dialog_buttons(dialog)[text].click()


class FakeProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode


class FakeScreen(QtCore.QObject):
    availableGeometryChanged = QtCore.Signal(QtCore.QRect)

    def __init__(self, area: QtCore.QRect, name: str = "", model: str = "", serial: str = "") -> None:
        super().__init__()
        self._area = area
        self._name = name
        self._model = model
        self._serial = serial

    def availableGeometry(self) -> QtCore.QRect:
        return self._area

    def name(self) -> str:
        return self._name

    def model(self) -> str:
        return self._model

    def serialNumber(self) -> str:
        return self._serial


@pytest.fixture
def opened_urls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    urls: list[str] = []

    def open_url(url) -> bool:
        urls.append(url.toLocalFile() or url.toString())
        return True

    monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", open_url)
    return urls


@pytest.fixture
def fake_launch(monkeypatch: pytest.MonkeyPatch):
    calls: list[str] = []
    outcome: dict[str, object] = {}

    def launch(application, tool_name, executables):
        calls.append(application.name)
        if "wait" in outcome:
            outcome["wait"].wait(5)
        if "error" in outcome:
            raise outcome["error"]
        process = outcome.get("process") or FakeProcess()
        return LaunchedApplication(application, process, outcome.get("output_path"), time.monotonic())

    monkeypatch.setattr("perutzms_launcher.ui.window.launch", launch)
    monkeypatch.setattr(window_module, "_START_DISPLAY_TIME", 0)
    return calls, outcome


def menu_action(button: QtWidgets.QToolButton, text: str) -> QtGui.QAction:
    return next(action for action in button.actions() if action.text() == text)


class TestStripWindow:
    @pytest.mark.parametrize(
        ("tools", "error", "rawtrace_badge", "xlsxpress_badge"),
        [
            ((tool("rawtrace-qc", ("gui",)), tool("xlsxpress")), None, None, None),
            ((tool("rawtrace-qc"),), None, Badge.INSTALLATION_CHANGE, Badge.NOT_INSTALLED),
            ((), UV_PROBLEM, Badge.UNKNOWN, Badge.UNKNOWN),
        ],
    )
    def test_shows_one_icon_per_application_with_its_state(
        self, fake_installed, refreshed, tools, error, rawtrace_badge, xlsxpress_badge
    ) -> None:
        fake_installed(*tools, error=error)

        window = refreshed()

        expected = [("RawTrace QC", rawtrace_badge), ("XlsxPress", xlsxpress_badge)]
        buttons = window.application_buttons
        assert [button.accessibleName() for button in buttons] == ["RawTrace QC", "XlsxPress"]
        for button, (name, badge) in zip(buttons, expected, strict=True):
            assert image(button.icon()) == drawn(name, badge, pale=error is not None)
        assert ("unknown" in buttons[0].toolTip().lower()) is (error is not None)
        assert window.uv_notice.isVisibleTo(window) is (error is not None)

    def test_every_button_has_a_name_for_screen_readers(self, fake_installed, refreshed) -> None:
        fake_installed()

        window = refreshed()

        names = [button.accessibleName() for button in window.findChildren(QtWidgets.QToolButton)]
        assert [button.accessibleName() for button in window.application_buttons] == ["RawTrace QC", "XlsxPress"]
        assert all(names)

    def test_icons_follow_the_mode_of_windows(self, qt_application, monkeypatch, fake_installed, refreshed) -> None:
        monkeypatch.setattr(icons_module, "current_colors", lambda: LIGHT)
        monkeypatch.setattr(window_module, "current_colors", lambda: LIGHT)
        fake_installed()
        window = refreshed()
        button = window.application_buttons[0]
        light = image(button.icon())
        light_notice = image(window.configuration_notice.icon())

        monkeypatch.setattr(icons_module, "current_colors", lambda: DARK)
        monkeypatch.setattr(window_module, "current_colors", lambda: DARK)
        qt_application.styleHints().colorSchemeChanged.emit(QtCore.Qt.ColorScheme.Dark)

        assert image(button.icon()) != light
        assert image(button.icon()) == drawn("RawTrace QC", Badge.NOT_INSTALLED)
        assert image(window.configuration_notice.icon()) != light_notice

    def test_line_between_tools_and_notices_lies_across_the_strip(self, fake_installed, refreshed) -> None:
        fake_installed()
        window = refreshed()

        window.choose_placement(Placement.BOTTOM)
        assert window._separator.width() < window._separator.height()
        window.choose_placement(Placement.LEFT)
        assert window._separator.width() > window._separator.height()

    @pytest.mark.parametrize("notice", ["uv_notice", "problems_notice"])
    def test_notice_shows_its_problem(self, fake_installed, refreshed, user_config_directory, notice) -> None:
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        (definitions / "broken.toml").write_text("[packages\n", encoding="utf-8")
        fake_installed(error=UV_PROBLEM)
        window = refreshed()

        getattr(window, notice).click()

        expected = "uv is missing" if notice == "uv_notice" else "broken.toml"
        assert any(expected in text for text in message_texts(window))

    def test_refresh_hides_notices_without_problems(self, fake_installed, refreshed, user_config_directory) -> None:
        broken = user_config_directory / "definitions" / "broken.toml"
        broken.parent.mkdir(parents=True)
        broken.write_text("[packages\n", encoding="utf-8")
        fake_installed(error=UV_PROBLEM)
        refreshed()
        broken.unlink()
        fake_installed()

        window = refreshed()

        assert not window.uv_notice.isVisibleTo(window)
        assert not window.problems_notice.isVisibleTo(window)

    def test_unexpected_error_in_refresh_is_logged_and_shown(
        self, monkeypatch, refreshed, caplog: pytest.LogCaptureFixture
    ) -> None:
        def refresh():
            raise RuntimeError("bug")

        monkeypatch.setattr("perutzms_launcher.strip.refresh", refresh)

        with caplog.at_level(logging.ERROR, logger="perutzms_launcher"):
            window = refreshed()

        errors = [record.exc_info[1] for record in caplog.records if record.exc_info]
        assert len(errors) == 1
        assert isinstance(errors[0], RuntimeError)
        assert any(TRY_AGAIN in text for text in message_texts(window))

    def test_error_in_a_slot_is_logged_and_shown_once(
        self, qt_application, window, monkeypatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def slot() -> None:
            raise RuntimeError("bug")

        monkeypatch.setattr(sys, "excepthook", sys.excepthook)
        install_excepthook(window)

        with caplog.at_level(logging.ERROR, logger="perutzms_launcher"):
            QtCore.QTimer.singleShot(0, slot)
            QtCore.QTimer.singleShot(0, slot)
            wait_until(qt_application, lambda: len(caplog.records) == 2)

        assert all(isinstance(record.exc_info[1], RuntimeError) for record in caplog.records)
        assert [TRY_AGAIN in text for text in message_texts(window)] == [True]

    @pytest.mark.parametrize(
        ("placement", "direction", "frameless"),
        [
            (Placement.BOTTOM, QtWidgets.QBoxLayout.Direction.LeftToRight, True),
            (Placement.WINDOW, QtWidgets.QBoxLayout.Direction.LeftToRight, False),
            (Placement.LEFT, QtWidgets.QBoxLayout.Direction.TopToBottom, True),
            (Placement.RIGHT, QtWidgets.QBoxLayout.Direction.TopToBottom, True),
        ],
    )
    def test_placement_chosen_in_the_settings_window_is_applied_and_saved_while_it_stays_open(
        self, qt_application, fake_installed, placement, direction, frameless
    ) -> None:
        fake_installed()
        start = Placement.WINDOW if placement == Placement.LEFT else Placement.LEFT
        window = StripWindow(Settings(placement=start))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        native_window = window.winId()
        window.settings_action.trigger()

        window.settings_window.general.placement_buttons[placement].click()
        qt_application.processEvents()

        area = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        assert load_settings().placement == placement
        assert window.isVisible()
        assert window.settings_window.isVisible()
        if placement == Placement.WINDOW:
            assert not window.settings_window.frameGeometry().contains(window.geometry())
        assert window.winId() != native_window
        assert window.layout().direction() == direction
        assert bool(window.windowFlags() & QtCore.Qt.WindowType.FramelessWindowHint) is frameless
        if placement == Placement.LEFT:
            assert window.x() == area.left()
            assert window.y() == area.top() + (area.height() - window.height()) // 2
        elif placement == Placement.RIGHT:
            assert window.x() + window.width() == area.left() + area.width()
            assert window.y() == area.top() + (area.height() - window.height()) // 2
        elif placement == Placement.BOTTOM:
            assert window.x() == area.left() + (area.width() - window.width()) // 2
            assert window.y() + window.height() == area.top() + area.height()
        shiboken6.delete(window)

    @pytest.mark.parametrize("placement", [Placement.RIGHT, Placement.BOTTOM])
    def test_large_icons_chosen_in_the_settings_window_enlarge_the_strip_at_its_place(
        self, qt_application, fake_installed, refreshed, window, placement
    ) -> None:
        fake_installed()
        window.choose_placement(placement)
        window.show()
        refreshed()
        medium = window.size()
        notice, line = window.configuration_notice, window._separator
        medium_notice = (notice.iconSize().width(), notice.font().pixelSize(), max(line.size().toTuple()))

        window.settings_window.general.icon_size_buttons[IconSize.LARGE].click()
        wait_until(qt_application, lambda: window.size() != medium)

        button = window.application_buttons[0]
        expected = application_icon(
            initials_picture("RawTrace QC", LARGE_ICON_SIZE), Badge.NOT_INSTALLED, size=LARGE_ICON_SIZE
        )
        size = button.iconSize()
        assert size == QtCore.QSize(LARGE_ICON_SIZE, LARGE_ICON_SIZE)
        assert button.icon().pixmap(size).toImage() == expected.pixmap(size).toImage()
        assert window.menu_button.size() == size
        large_notice = (notice.iconSize().width(), notice.font().pixelSize(), max(line.size().toTuple()))
        assert all(large > before for large, before in zip(large_notice, medium_notice, strict=True))
        area = window.screen().availableGeometry()
        if placement == Placement.RIGHT:
            assert window.geometry().right() == area.right()
            assert abs(window.geometry().center().y() - area.center().y()) <= 1
        else:
            assert window.geometry().bottom() == area.bottom()
            assert abs(window.geometry().center().x() - area.center().x()) <= 1
        assert load_settings().icon_size is IconSize.LARGE

    def test_small_icons_are_centred_beside_notices_that_stay_readable(
        self, fake_installed, fake_update, refreshed, window
    ) -> None:
        fake_installed()
        _, outcome = fake_update
        outcome["configuration"] = NEW_CONFIGURATION
        window.show()
        refreshed()
        notice, button = window.configuration_notice, window.application_buttons[0]
        medium_font = notice.font().pixelSize()

        window.settings_window.general.icon_size_buttons[IconSize.SMALL].click()
        window._layout.activate()

        assert button.iconSize() == QtCore.QSize(SMALL_ICON_SIZE, SMALL_ICON_SIZE)
        assert notice.font().pixelSize() == medium_font
        assert window._layout.contentsRect().width() > button.width()
        assert abs(button.geometry().center().x() - window.rect().center().x()) <= 1

    def test_behaviour_chosen_in_the_settings_window_sets_on_top_for_edge_placements_only(
        self, qt_application, fake_installed
    ) -> None:
        fake_installed()
        window = StripWindow(Settings(placement=Placement.LEFT, behaviour=Behaviour.NORMAL))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        on_top_flag = QtCore.Qt.WindowType.WindowStaysOnTopHint
        assert not (window.windowFlags() & on_top_flag)
        assert window.settings_window.general.behaviour_buttons[Behaviour.NORMAL].isChecked()
        assert all(button.isEnabled() for button in window.settings_window.general.behaviour_buttons.values())

        window.settings_window.general.behaviour_buttons[Behaviour.ON_TOP].click()
        qt_application.processEvents()

        assert bool(window.windowFlags() & on_top_flag)
        assert window.settings_window.general.behaviour_buttons[Behaviour.ON_TOP].isChecked()
        assert window.isVisible()
        assert load_settings() == Settings(placement=Placement.LEFT, behaviour=Behaviour.ON_TOP)

        window.settings_window.general.placement_buttons[Placement.WINDOW].click()
        qt_application.processEvents()

        assert not (window.windowFlags() & on_top_flag)
        assert window.settings_window.general.behaviour_buttons[Behaviour.ON_TOP].isChecked()
        assert not any(button.isEnabled() for button in window.settings_window.general.behaviour_buttons.values())

        window.settings_window.general.placement_buttons[Placement.BOTTOM].click()
        qt_application.processEvents()

        assert bool(window.windowFlags() & on_top_flag)
        assert window.settings_window.general.behaviour_buttons[Behaviour.ON_TOP].isChecked()
        assert all(button.isEnabled() for button in window.settings_window.general.behaviour_buttons.values())

        window.settings_window.general.behaviour_buttons[Behaviour.NORMAL].click()
        qt_application.processEvents()

        assert not (window.windowFlags() & on_top_flag)
        assert window.settings_window.general.behaviour_buttons[Behaviour.NORMAL].isChecked()
        assert load_settings() == Settings(placement=Placement.BOTTOM, behaviour=Behaviour.NORMAL)
        shiboken6.delete(window)

    @pytest.mark.parametrize("placement", [Placement.LEFT, Placement.RIGHT, Placement.BOTTOM])
    def test_auto_hide_collapses_after_startup_follows_resize_and_clears_when_switched(
        self, qt_application, fake_installed, fake_update, manual_hide_timer, placement: Placement
    ) -> None:
        fake_installed()
        _, outcome = fake_update
        window = StripWindow(Settings(placement=placement, behaviour=Behaviour.AUTO_HIDE))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        on_top_flag = QtCore.Qt.WindowType.WindowStaysOnTopHint
        assert bool(window.windowFlags() & on_top_flag)

        wait_until(qt_application, window.isActiveWindow)
        assert window._hide_timer.interval() == window_module._AUTO_HIDE_START_DELAY
        fire_hide_timer(window)
        edge = window_module._AUTO_HIDE_EDGE_WIDTH

        def edge_rect() -> QtCore.QRect:
            if placement == Placement.LEFT:
                return QtCore.QRect(0, 0, edge, window.height())
            if placement == Placement.RIGHT:
                return QtCore.QRect(window.width() - edge, 0, edge, window.height())
            return QtCore.QRect(0, window.height() - edge, window.width(), edge)

        assert window.mask().boundingRect() == edge_rect()

        old_size = window.size()
        outcome["configuration"] = NEW_CONFIGURATION
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: window.configuration_notice.isVisibleTo(window))
        wait_until(qt_application, lambda: window.size() != old_size)
        assert window.mask().boundingRect() == edge_rect()

        window.settings_window.general.placement_buttons[Placement.WINDOW].click()
        qt_application.processEvents()
        assert window.mask().isEmpty()
        assert not (window.windowFlags() & on_top_flag)

        window.settings_window.general.placement_buttons[placement].click()
        wait_until(qt_application, window.isActiveWindow)
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        window.settings_window.general.behaviour_buttons[Behaviour.NORMAL].click()
        qt_application.processEvents()
        assert window.mask().isEmpty()
        assert not (window.windowFlags() & on_top_flag)

        window.settings_window.general.behaviour_buttons[Behaviour.AUTO_HIDE].click()
        qt_application.processEvents()
        assert bool(window.windowFlags() & on_top_flag)
        assert load_settings() == Settings(placement=placement, behaviour=Behaviour.AUTO_HIDE)
        wait_until(qt_application, window.isActiveWindow)
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        shiboken6.delete(window)

    @pytest.mark.parametrize("collapsed", [False, True])
    @pytest.mark.parametrize("placement", [Placement.LEFT, Placement.RIGHT, Placement.BOTTOM])
    def test_done_notice_opens_beside_the_visible_strip_towards_the_screen(
        self, qt_application, fake_installed, manual_hide_timer, placement: Placement, collapsed: bool
    ) -> None:
        fake_installed()
        behaviour = Behaviour.AUTO_HIDE if collapsed else Behaviour.NORMAL
        window = StripWindow(Settings(placement=placement, behaviour=behaviour))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        frame = window.frameGeometry()
        visible = frame
        if collapsed:
            fire_hide_timer(window)
            visible = window.mask().boundingRect().translated(frame.topLeft())

        window._show_done_notice("Done.")

        notice = window.done_notice.frameGeometry()
        assert not notice.intersects(visible)
        if placement == Placement.LEFT:
            assert notice.left() > visible.left()
        elif placement == Placement.RIGHT:
            assert notice.right() < visible.right()
        else:
            assert notice.bottom() < visible.bottom()
        shiboken6.delete(window)

    def test_auto_hide_shows_on_enter_and_hides_after_leave(
        self, qt_application, fake_installed, manual_hide_timer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_installed()
        window = StripWindow(Settings(placement=Placement.LEFT, behaviour=Behaviour.AUTO_HIDE))
        window.show()
        window.refresh()
        wait_until(qt_application, window.isActiveWindow)
        fire_hide_timer(window)
        assert not window.mask().isEmpty()

        point = QtCore.QPointF(1, 1)
        QtWidgets.QApplication.sendEvent(window, QtGui.QEnterEvent(point, point, point))
        assert window.mask().isEmpty()

        monkeypatch.setattr(StripWindow, "isActiveWindow", lambda _self: False)
        QtWidgets.QApplication.sendEvent(window, QtCore.QEvent(QtCore.QEvent.Type.ActivationChange))
        assert not window._hide_timer.isActive()

        QtWidgets.QApplication.sendEvent(window, QtCore.QEvent(QtCore.QEvent.Type.Leave))
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        shiboken6.delete(window)

    def test_auto_hide_shows_on_activation_and_hides_on_deactivation_without_hover(
        self, qt_application, fake_installed, manual_hide_timer, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        fake_installed()
        window = StripWindow(Settings(placement=Placement.LEFT, behaviour=Behaviour.AUTO_HIDE))
        window.show()
        window.refresh()
        wait_until(qt_application, window.isActiveWindow)
        fire_hide_timer(window)
        assert not window.mask().isEmpty()

        active = True
        monkeypatch.setattr(StripWindow, "isActiveWindow", lambda _self: active)
        QtWidgets.QApplication.sendEvent(window, QtCore.QEvent(QtCore.QEvent.Type.ActivationChange))
        assert window.mask().isEmpty()

        active = False
        QtWidgets.QApplication.sendEvent(window, QtCore.QEvent(QtCore.QEvent.Type.ActivationChange))
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        shiboken6.delete(window)

    @pytest.mark.parametrize("blocker", ["strip-menu", "icon-menu", "startup-message", "list-dialog"])
    def test_auto_hide_stays_open_while_a_menu_or_dialog_is_open(
        self, qt_application, fake_installed, manual_hide_timer, blocker: str
    ) -> None:
        fake_installed()
        window = StripWindow(Settings(placement=Placement.LEFT, behaviour=Behaviour.AUTO_HIDE))
        window.show()
        if blocker == "startup-message":
            widget: QtWidgets.QWidget = show_message(window, "Title", "Hello", "Text")
            window.refresh()
            wait_until(qt_application, window.refresh_action.isEnabled)
        else:
            window.refresh()
            wait_until(qt_application, window.refresh_action.isEnabled)
            point = QtCore.QPointF(1, 1)
            QtWidgets.QApplication.sendEvent(window, QtGui.QEnterEvent(point, point, point))
            assert window.mask().isEmpty()
            if blocker == "strip-menu":
                window.menu.popup(window.pos())
                widget = window.menu
            elif blocker == "icon-menu":
                icon_menu = QtWidgets.QMenu(window.application_buttons[0])
                icon_menu.addAction("Information")
                icon_menu.popup(window.pos())
                widget = icon_menu
            else:
                ask_about_changes(
                    window,
                    "Title",
                    "Question?",
                    details="Details",
                    changes=(DEMO_CHANGE,),
                    note="",
                    accept_text="Accept",
                    on_accept=lambda: None,
                )
                widget = question(window)
            QtWidgets.QApplication.sendEvent(window, QtCore.QEvent(QtCore.QEvent.Type.Leave))

        fire_hide_timer(window)
        assert window.mask().isEmpty()

        widget.close()
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        shiboken6.delete(window)

    def test_auto_hide_collapses_while_the_settings_window_is_open(self, qt_application, manual_hide_timer) -> None:
        window = StripWindow(Settings(placement=Placement.LEFT))
        window.show()
        window.settings_action.trigger()

        window.settings_window.general.behaviour_buttons[Behaviour.AUTO_HIDE].click()
        wait_until(qt_application, window.settings_window.isActiveWindow)
        fire_hide_timer(window)

        assert not window.mask().isEmpty()
        assert window.settings_window.isVisible()
        shiboken6.delete(window)

    def test_first_start_message_opens_the_settings_window(self, window) -> None:
        window.explain_first_start()

        answer(question(window), "Open settings")

        assert window.settings_window.isVisible()

    def test_closing_the_strip_closes_the_settings_window(self, window) -> None:
        window.show()
        window.settings_action.trigger()

        window.close()

        assert not window.settings_window.isVisible()

    def test_strip_moves_back_into_place_when_the_screen_changes(self, qt_application, window) -> None:
        window.show()
        screen = QtGui.QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        window.setGeometry(area.left() + 100, area.top() + 10, window.width(), window.height())

        screen.availableGeometryChanged.emit(area)

        assert window.x() == area.left()
        assert window.y() == area.top() + (area.height() - window.height()) // 2

    def test_window_is_not_placed_again_after_it_was_moved(self, qt_application, fake_installed) -> None:
        fake_installed()
        window = StripWindow(Settings(placement=Placement.LEFT))
        window.show()
        window.choose_placement(Placement.WINDOW)
        screen = QtGui.QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        window.move(area.left() + 100, area.top() + 50)
        position = window.pos()
        size = window.size()

        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        screen.availableGeometryChanged.emit(area)
        qt_application.processEvents()

        assert window.size() != size
        assert window.pos() == position
        shiboken6.delete(window)

    def test_strip_follows_and_stays_on_a_second_screen(
        self, qt_application, window, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        window.show()
        second = FakeScreen(QtCore.QRect(1920, 100, 1280, 720))
        monkeypatch.setattr(window, "screen", lambda: second)

        window._screen_changed(second)
        wait_until(qt_application, lambda: window.x() == 1920)
        assert window.y() == 100 + (720 - window.height()) // 2
        assert window._settings.screen is None
        assert load_settings().screen is None

        second._area = QtCore.QRect(1920, 140, 1280, 680)
        second.availableGeometryChanged.emit(second._area)
        assert window.x() == 1920
        assert window.y() == 140 + (680 - window.height()) // 2

        primary = QtGui.QGuiApplication.primaryScreen()
        current_screen = second
        monkeypatch.setattr(window, "screen", lambda: current_screen)
        handle = window.windowHandle()
        original_destroy = handle.destroy

        def destroy_and_reset_screen() -> None:
            nonlocal current_screen
            current_screen = primary
            original_destroy()

        monkeypatch.setattr(handle, "destroy", destroy_and_reset_screen)
        window.choose_placement(Placement.BOTTOM)
        assert window.x() == 1920 + (1280 - window.width()) // 2
        assert window.y() + window.height() == 140 + 680

        window.windowHandle().screenChanged.emit(primary)
        wait_until(
            qt_application,
            lambda: (
                window.x()
                == primary.availableGeometry().left() + (primary.availableGeometry().width() - window.width()) // 2
            ),
        )

        current_screen = second
        window.choose_placement(Placement.WINDOW)
        assert window.pos() == second._area.center() - window.rect().center()

    def test_normal_window_refits_size_without_moving_when_screen_changes(
        self, qt_application, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(window_module, "_REFIT_DELAY", 1)
        window = StripWindow(Settings(placement=Placement.WINDOW))
        window.show()
        window.move(100, 50)
        position = window.pos()
        second = FakeScreen(QtCore.QRect(1920, 0, 1280, 720))
        monkeypatch.setattr(StripWindow, "screen", lambda _self: second)
        resized: list[QtCore.QSize] = []
        original_resize = StripWindow.resize

        def record_resize(self, *args) -> None:
            if len(args) == 1 and isinstance(args[0], QtCore.QSize):
                resized.append(args[0])
            original_resize(self, *args)

        monkeypatch.setattr(StripWindow, "resize", record_resize)

        window._screen_changed(second)
        wait_until(qt_application, lambda: bool(resized))

        assert resized == [window.sizeHint()]
        assert window.pos() == position
        shiboken6.delete(window)

    def test_strip_moves_to_remaining_screen_when_its_screen_is_removed(
        self, qt_application, window, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        window.show()
        second = FakeScreen(QtCore.QRect(1920, 100, 1280, 720))
        monkeypatch.setattr(window, "screen", lambda: second)
        window._screen_changed(second)
        wait_until(qt_application, lambda: window.x() == 1920)

        window._screen_removed(second)

        area = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        assert window.x() == area.left()
        assert window.y() == area.top() + (area.height() - window.height()) // 2

    def test_screens_are_listed_in_the_settings_window_only_with_several(
        self, qt_application, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        primary = FakeScreen(QtCore.QRect(0, 0, 1920, 1080), name=r"\\.\DISPLAY1")
        second = FakeScreen(
            QtCore.QRect(1920, 100, 1280, 720), name="LF27T450F (1)", model="LF27T450F", serial="SN000001"
        )
        third = FakeScreen(QtCore.QRect(3200, 0, 1920, 1080), name="Projector")
        screens = [primary]
        monkeypatch.setattr(QtGui.QGuiApplication, "screens", staticmethod(lambda: list(screens)))
        monkeypatch.setattr(QtGui.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))

        window = StripWindow()
        page = window.settings_window.general
        assert not page.screen_box.isVisibleTo(page)

        screens.extend([second, third])
        window._screen_added(second)
        assert page.screen_box.isVisibleTo(page)
        assert [page.screen_box.itemText(index) for index in range(page.screen_box.count())] == [
            "Screen 1 (primary)",
            "LF27T450F (1)",
            "Projector",
        ]
        assert page.screen_box.currentIndex() == 0

        page.screen_box.activated.emit(1)
        assert window.x() == 1920
        assert load_settings().screen == "LF27T450F:SN000001"
        assert page.screen_box.currentIndex() == 1

        page.screen_box.activated.emit(2)
        assert window.x() == 3200
        assert load_settings().screen == "Projector"
        shiboken6.delete(window)

    @pytest.mark.parametrize("placement", [Placement.LEFT, Placement.WINDOW])
    def test_saved_screen_is_used_at_start_and_choosing_another_moves_there(
        self, qt_application, monkeypatch: pytest.MonkeyPatch, placement: Placement
    ) -> None:
        primary = FakeScreen(QtCore.QRect(0, 0, 1920, 1080), name="Primary", model="M1", serial="S1")
        second = FakeScreen(QtCore.QRect(1920, 100, 1280, 720), name="Second", model="M2", serial="S2")
        monkeypatch.setattr(QtGui.QGuiApplication, "screens", staticmethod(lambda: [primary, second]))
        monkeypatch.setattr(QtGui.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))

        window = StripWindow(Settings(placement=placement, screen="M2:S2"))
        if placement == Placement.WINDOW:
            assert window.pos() == second.availableGeometry().center() - window.rect().center()
        else:
            assert window.x() == 1920

        window.settings_window.general.screen_box.activated.emit(0)
        if placement == Placement.WINDOW:
            assert window.pos() == primary.availableGeometry().center() - window.rect().center()
        else:
            assert window.x() == 0
        assert load_settings().screen == "M1:S1"
        shiboken6.delete(window)

    def test_missing_screen_falls_back_without_changing_setting_and_returns_when_connected(
        self, qt_application, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        primary = FakeScreen(QtCore.QRect(0, 0, 1920, 1080), name="Primary", model="M1", serial="S1")
        second = FakeScreen(
            QtCore.QRect(1920, 100, 1280, 720), name="LF27T450F (2)", model="LF27T450F", serial="SN000001"
        )
        screens = [primary]
        monkeypatch.setattr(QtGui.QGuiApplication, "screens", staticmethod(lambda: list(screens)))
        monkeypatch.setattr(QtGui.QGuiApplication, "primaryScreen", staticmethod(lambda: primary))
        settings = Settings(screen="LF27T450F:SN000001")
        save_settings(settings)

        window = StripWindow(settings)
        assert window.x() == 0
        assert window._settings.screen == "LF27T450F:SN000001"
        assert load_settings().screen == "LF27T450F:SN000001"

        screens.append(second)
        window._screen_added(second)
        assert window.x() == 1920

        screens.remove(second)
        window._screen_removed(second)
        assert window.x() == 0
        assert window._settings.screen == "LF27T450F:SN000001"
        assert load_settings().screen == "LF27T450F:SN000001"
        page = window.settings_window.general
        assert not page.screen_box.isVisibleTo(page)
        shiboken6.delete(window)


class TestSettingsNotSaved:
    def test_changes_apply_and_the_message_is_shown_once(self, window, user_config_directory: Path) -> None:
        (user_config_directory / "settings.toml").mkdir(parents=True)

        window.settings_window.general.placement_buttons[Placement.BOTTOM].click()
        window.settings_window.general.behaviour_buttons[Behaviour.ON_TOP].click()

        assert window._settings == Settings(Placement.BOTTOM, behaviour=Behaviour.ON_TOP)
        assert ["settings.toml" in text for text in message_texts(window)] == [True]


class TestApplicationActions:
    @pytest.mark.parametrize(
        ("tools", "error", "index", "launched", "information"),
        [
            ((tool("rawtrace-qc", ("gui",)),), None, 0, ["RawTrace QC"], None),
            ((tool("xlsxpress"),), None, 1, [], "Version 1.0 installed"),
            ((), UV_PROBLEM, 0, [], "State unknown"),
        ],
    )
    def test_left_click_launches_or_shows_information(
        self, qt_application, fake_installed, fake_launch, refreshed, tools, error, index, launched, information
    ) -> None:
        fake_installed(*tools, error=error)
        calls, _ = fake_launch
        window = refreshed()
        button = window.application_buttons[index]

        button.click()
        wait_until(qt_application, lambda: button.activity is None)

        assert calls == launched
        texts = message_texts(window)
        assert len(texts) == (information is not None)
        if information is not None:
            assert information in texts[0]

    def test_information_of_a_git_package_following_tags_names_the_versions(
        self, qt_application, fake_installed, fake_launch, refreshed, user_config_directory
    ) -> None:
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        (definitions / "git.toml").write_text(
            "[packages.xlsxpress]\nsource = 'git'\nurl = 'https://example.org/lab/xlsxpress'\nversion = '<1'\n",
            encoding="utf-8",
        )
        fake_installed(tool("xlsxpress"))
        window = refreshed()
        button = window.application_buttons[1]

        button.click()
        wait_until(qt_application, lambda: button.activity is None)

        text = message_texts(window)[0]
        assert "https://example.org/lab/xlsxpress, newest release tag" in text
        assert "<1" in text

    def test_second_click_is_ignored_while_starting_and_finished_processes_are_dropped(
        self, qt_application, fake_installed, fake_launch, refreshed
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        calls, outcome = fake_launch
        window = refreshed()
        button = window.application_buttons[0]
        finished, running = FakeProcess(), FakeProcess()
        outcome["process"] = finished
        menu_action(button, "Start").trigger()
        wait_until(qt_application, lambda: button.activity is None)
        finished.returncode = 0
        release = threading.Event()
        outcome.update(process=running, wait=release)

        button.click()
        button.click()
        assert button.activity is Activity.STARTING
        assert "Starting…" in button.toolTip()
        assert not menu_action(button, "Uninstall…").isEnabled()
        assert menu_action(button, "Details").isEnabled()
        assert not menu_action(button, "Start").isEnabled()
        assert image(button.icon()) == drawn("RawTrace QC", None)
        release.set()
        wait_until(qt_application, lambda: button.activity is None)
        button.click()

        assert len(calls) == 2
        assert [launched.process for launched in window.launched] == [running]

    def test_start_is_shown_for_a_while_also_on_the_new_buttons_after_a_refresh(
        self, qt_application, fake_installed, fake_launch, refreshed, monkeypatch
    ) -> None:
        monkeypatch.setattr(window_module, "_START_DISPLAY_TIME", 60_000)
        fake_installed(tool("rawtrace-qc", ("gui",)))
        window = refreshed()
        window.application_buttons[0].click()
        wait_until(qt_application, lambda: len(window.launched) == 1)

        refreshed()

        assert [button.activity for button in window.application_buttons] == [Activity.STARTING, None]

    def test_late_failure_of_one_of_two_applications_shows_one_message(
        self, qt_application, fake_installed, fake_launch, opened_urls, refreshed, tmp_path
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        _, outcome = fake_launch
        window = refreshed()
        button = window.application_buttons[0]
        failing, running = FakeProcess(), FakeProcess()
        failing_output, running_output = tmp_path / "failing.log", tmp_path / "running.log"
        failing_output.write_text("it broke")
        for process, output_path in ((failing, failing_output), (running, running_output)):
            outcome.update(process=process, output_path=output_path)
            menu_action(button, "Start").trigger()
            wait_until(qt_application, lambda: button.activity is None)
        assert window._watch_timer.isActive()

        failing.returncode = 1
        window._watch_timer.timeout.emit()
        window._watch_timer.timeout.emit()

        [box] = window.findChildren(QtWidgets.QDialog)
        assert "RawTrace QC" in dialog_text(box)
        answer(box, "Show output")
        assert [Path(url) for url in opened_urls] == [failing_output]
        assert [launched.process for launched in window.launched] == [running]
        assert window._watch_timer.isActive()

    def test_applications_are_no_longer_checked_after_the_watch_time(
        self, qt_application, fake_installed, fake_launch, refreshed, monkeypatch
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        window = refreshed()
        button = window.application_buttons[0]
        button.click()
        wait_until(qt_application, lambda: button.activity is None)

        monkeypatch.setattr("perutzms_launcher.launch.WATCH_TIME", 0)
        window._watch_timer.timeout.emit()

        assert not window._watch_timer.isActive()
        assert len(window.launched) == 1

    @pytest.mark.parametrize("output_path", [None, Path("rawtrace-qc-gui.log")])
    def test_launch_error_shows_its_message_and_output(
        self, qt_application, fake_installed, fake_launch, opened_urls, refreshed, output_path
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        _, outcome = fake_launch
        outcome["error"] = LaunchError("RawTrace QC stopped.", output_path=output_path)
        window = refreshed()
        button = window.application_buttons[0]

        button.click()
        wait_until(qt_application, lambda: button.activity is None)

        [box] = window.findChildren(QtWidgets.QDialog)
        assert "RawTrace QC stopped." in dialog_text(box)
        assert ("Show output" in dialog_buttons(box)) is (output_path is not None)
        if output_path is not None:
            answer(box, "Show output")
            assert [Path(url) for url in opened_urls] == [output_path]

    @pytest.mark.parametrize(
        ("tools", "broken", "entries"),
        [
            (
                (tool("rawtrace-qc", ("gui",)),),
                (),
                ["RawTrace QC, 1.0 installed", "Start", "Update…", "", "Documentation", "Details", ""]
                + ["Reinstall…", "Uninstall…"],
            ),
            (
                (),
                ("rawtrace-qc",),
                ["RawTrace QC, Damaged", "Repair…", "", "Documentation", "Details", "", "Uninstall…"],
            ),
        ],
    )
    def test_menu_starts_with_the_main_action(self, fake_installed, refreshed, tools, broken, entries) -> None:
        fake_installed(*tools, broken=broken)

        button = refreshed().application_buttons[0]

        assert [action.text() for action in button.actions()] == entries

    def test_open_menu_closes_when_a_refresh_replaces_the_buttons(
        self, qt_application, fake_installed, refreshed
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        button = refreshed().application_buttons[0]
        position = QtCore.QPoint(3, 3)
        event = QtGui.QContextMenuEvent(QtGui.QContextMenuEvent.Reason.Mouse, position, button.mapToGlobal(position))

        qt_application.sendEvent(button, event)
        qt_application.activePopupWidget().close()
        qt_application.sendEvent(button, event)
        menu = qt_application.activePopupWidget()
        assert menu.actions() == button.actions()
        assert menu.actions()[0].defaultWidget().isVisibleTo(menu)
        refreshed()
        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)

        assert not shiboken6.isValid(menu)
        assert qt_application.activePopupWidget() is None

    def test_tool_texts_are_shown_as_plain_text(self, fake_installed, refreshed, user_config_directory) -> None:
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        (definitions / "name.toml").write_text(
            "[packages.rawtrace-qc.applications.gui]\nname = '<i>A</i>'\n", encoding="utf-8"
        )
        fake_installed()

        assert "&lt;i&gt;A&lt;/i&gt;" in refreshed().application_buttons[0].toolTip()

    def test_documentation_opens_in_the_browser(self, fake_installed, opened_urls, refreshed) -> None:
        fake_installed()
        window = refreshed()

        menu_action(window.application_buttons[0], "Documentation").trigger()

        assert opened_urls == ["https://github.com/maxperutzlabs-ms/rawtrace-qc"]

    def test_strip_menu_opens_the_log(self, window, opened_urls, user_log_directory) -> None:
        window.log_action.trigger()

        assert [Path(url) for url in opened_urls] == [user_log_directory / "perutzms-launcher.log"]

    @pytest.mark.parametrize("blocked", [False, True])
    def test_tools_page_creates_and_opens_the_definitions_folder(
        self, window, opened_urls, user_config_directory, blocked
    ) -> None:
        folder = user_config_directory / "definitions"
        if blocked:
            user_config_directory.write_text("")

        window.settings_window.tools.folder_button.click()

        assert folder.is_dir() != blocked
        assert [Path(url) for url in opened_urls] == ([] if blocked else [folder])
        assert len(message_texts(window)) == blocked

    def test_strip_menu_opens_the_documentation(self, window, opened_urls) -> None:
        next(action for action in window.menu.actions() if action.text() == "Help && documentation").trigger()

        assert opened_urls == [HELP_URL]

    def test_about_page_opens_the_pages_and_the_log(self, window, opened_urls, user_log_directory) -> None:
        for button in window.settings_window.about.buttons.values():
            button.click()

        assert opened_urls[0] == HELP_URL
        assert [Path(url) for url in opened_urls[1:3]] == [
            user_log_directory / "perutzms-launcher.log",
            user_log_directory,
        ]
        assert opened_urls[3] == REPORT_URL

    def test_strip_menu_shows_the_launcher_version(self, window) -> None:
        action = window.menu.actions()[0]

        assert action.text() == f"PerutzMS Launcher {__version__}"
        assert not action.isEnabled()


@pytest.fixture
def fake_operation(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, Action]] = []
    outcome: dict[str, object] = {}

    def run(name: str, action: Action, cooldowns: Cooldowns | None = None) -> None:
        calls.append((name, action))
        outcome["cooldowns"] = cooldowns
        if "wait" in outcome:
            outcome["wait"].wait(5)
        if "error" in outcome and name in outcome.get("failing", [name]):
            raise outcome["error"]

    for module in ("ui.window", "strip"):
        monkeypatch.setattr(
            f"perutzms_launcher.{module}.run_operation",
            lambda application, action, cooldowns: run(application.application.name, action, cooldowns),
        )
    monkeypatch.setattr(
        "perutzms_launcher.ui.window.uninstall", lambda name, *, executables: run(name, Action.UNINSTALL)
    )
    return calls, outcome


DEMO_DEFINITION = """
[packages.demo]
distribution = "demo-tool"
source = "pypi"

[packages.demo.applications.gui]
name = "Demo"
entry_point = "demo-tool"

[packages.demo.applications.cli]
name = "Demo CLI"

[packages.demo.applications.hidden]
name = "Demo Hidden"
entry_point = "demo-hidden"
visible = false
"""


@pytest.fixture
def demo_definition(user_config_directory: Path) -> None:
    definitions = user_config_directory / "definitions"
    definitions.mkdir(parents=True)
    (definitions / "demo.toml").write_text(DEMO_DEFINITION, encoding="utf-8")


class TestUvTimeout:
    @pytest.fixture
    def timed_out(self, fake_installed, refreshed, tmp_path) -> StripWindow:
        program = tmp_path / "rawtrace-qc-gui.exe"
        program.touch()
        installed = replace(tool("rawtrace-qc", ("gui",)), executables={"rawtrace-qc-gui": program})
        fake_installed(installed)
        refreshed()
        fake_installed(error=UV_TIMEOUT)
        return refreshed()

    def test_known_tool_can_be_started_while_its_state_is_unknown(self, qt_application, fake_launch, timed_out) -> None:
        button = timed_out.application_buttons[0]

        button.click()
        wait_until(qt_application, lambda: button.activity is None)

        assert fake_launch[0] == ["RawTrace QC"]
        assert "can be started" in button.toolTip().lower()
        assert image(button.icon()) == drawn("RawTrace QC", Badge.UNKNOWN)

    def test_refreshes_once_more_and_then_waits_for_the_user_or_the_daily_check(
        self, qt_application, fake_update, timed_out
    ) -> None:
        assert timed_out._retry_timer.isActive()

        timed_out._retry_timer.timeout.emit()
        assert timed_out._refreshing
        wait_until(qt_application, timed_out.refresh_action.isEnabled)

        assert not timed_out._retry_timer.isActive()
        timed_out._check_timer.timeout.emit()
        assert timed_out._refreshing
        wait_until(qt_application, timed_out.refresh_action.isEnabled)
        assert not timed_out._retry_timer.isActive()
        assert len(fake_update[0]) == 1

    def test_due_check_runs_after_the_retry(self, qt_application, fake_installed, fake_update, refreshed) -> None:
        fake_installed(error=UV_TIMEOUT)
        window = refreshed()
        assert fake_update[0] == []

        fake_installed(tool("rawtrace-qc", ("gui",)))
        window._retry_timer.timeout.emit()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert fake_update[0] == [["rawtrace-qc", "xlsxpress"]]
        assert not window.uv_notice.isVisibleTo(window)
        assert "Update…" in [action.text() for action in window.application_buttons[0].actions()]

    def test_retry_waits_while_the_strip_is_busy(
        self, qt_application, fake_installed, fake_update, monkeypatch, timed_out
    ) -> None:
        release = threading.Event()

        def download(address: str) -> DownloadedConfiguration:
            release.wait(5)
            raise DefaultConfigurationError("no network")

        monkeypatch.setattr(window_module, "download_default_configuration", download)
        timed_out._download_configuration("https://example.org/tools.toml")
        timed_out._retry_timer.stop()

        timed_out._retry_timer.timeout.emit()

        assert not timed_out._refreshing
        assert timed_out._retry_timer.isActive()
        release.set()
        wait_until(qt_application, timed_out.refresh_action.isEnabled)
        for dialog in timed_out.findChildren(QtWidgets.QDialog):
            dialog.close()


class TestOperations:
    @pytest.mark.parametrize(
        ("tools", "index", "trigger", "action", "accept"),
        [
            ((), 1, None, Action.INSTALL, True),
            ((), 0, "Install…", Action.INSTALL, True),
            ((tool("rawtrace-qc", ("gui",)),), 0, "Update…", Action.UPDATE, True),
            ((tool("rawtrace-qc"),), 0, "Reinstall…", Action.REINSTALL, True),
            ((tool("rawtrace-qc", ("gui",)),), 0, "Uninstall…", Action.UNINSTALL, True),
            ((tool("rawtrace-qc", ("gui",)),), 0, "Uninstall…", Action.UNINSTALL, False),
        ],
    )
    def test_operation_asks_first_and_runs_only_when_accepted(
        self, qt_application, fake_installed, fake_operation, refreshed, tools, index, trigger, action, accept
    ) -> None:
        fake_installed(*tools)
        calls, _ = fake_operation
        window = refreshed()
        button = window.application_buttons[index]
        name = button.accessibleName()

        if trigger is None:
            button.click()
        else:
            menu_action(button, trigger).trigger()
        box = question(window)
        assert name in dialog_text(box)
        [default] = [text for text, button in dialog_buttons(box).items() if button.isDefault()]
        assert [text for text, button in dialog_buttons(box).items() if is_filled(button)] == [default]
        assert default == ("Cancel" if action is Action.UNINSTALL else action.capitalize())
        answer(box, action.capitalize() if accept else "Cancel")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert calls == ([(name, action)] if accept else [])

    def test_check_and_operation_use_the_cooldowns_of_the_window_and_the_list_of_tools(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed, window
    ) -> None:
        path = accepted_default_configuration_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEMO_DEFINITION + "[cooldowns]\ndemo-tool = 1\n", encoding="utf-8")
        fake_installed(tool("demo-tool"))
        window._settings = Settings(cooldown=None, package_cooldowns={"demo-lib": 0})
        expected = Cooldowns(general=None, packages={"perutzms-launcher": 1, "demo-tool": 1, "demo-lib": 0})

        refreshed()
        assert fake_update[1]["cooldowns"] == expected
        menu_action(window.application_buttons[0], "Update…").trigger()
        answer(question(window), "Update")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert fake_operation[1]["cooldowns"] == expected

    def test_click_on_a_broken_tool_offers_the_repair(
        self, qt_application, fake_installed, fake_operation, refreshed
    ) -> None:
        fake_installed(broken=("rawtrace-qc",))
        window = refreshed()
        button = window.application_buttons[0]

        button.click()

        assert "damaged" in button.toolTip()
        assert "damaged" in dialog_text(question(window))
        answer(question(window), "Repair")
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert fake_operation[0] == [("RawTrace QC", Action.REINSTALL)]
        assert window.done_notice.text() == "RawTrace QC is repaired"

    @pytest.mark.parametrize(
        ("extras", "expected"),
        [(("gui",), "newest version"), ((), "differently from its definition")],
    )
    def test_reinstall_confirmation_explains_the_state(
        self, fake_installed, fake_operation, refreshed, extras, expected
    ) -> None:
        fake_installed(tool("rawtrace-qc", extras))
        window = refreshed()

        menu_action(window.application_buttons[0], "Reinstall…").trigger()

        details = dialog_text(question(window))
        assert expected in details
        assert "older version" in details

    def test_uninstall_lists_every_application_of_the_package(
        self, fake_installed, fake_operation, refreshed, demo_definition
    ) -> None:
        fake_installed(tool("demo-tool"))
        window = refreshed()

        menu_action(window.application_buttons[2], "Uninstall…").trigger()

        details = dialog_text(question(window))
        assert all(name in details for name in ("Demo", "Demo CLI", "Demo Hidden"))

    @pytest.mark.parametrize(
        "error",
        [
            None,
            UvError("xlsxpress could not be installed.", command=["uv"], returncode=1, stdout="", stderr=""),
            RuntimeError("bug"),
        ],
    )
    def test_operation_blocks_other_operations_and_refresh_but_not_launch(
        self,
        qt_application,
        fake_installed,
        fake_operation,
        fake_launch,
        refreshed,
        demo_definition,
        monkeypatch,
        error,
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        calls, outcome = fake_operation
        release = threading.Event()
        outcome.update(wait=release)
        if error is not None:
            outcome["error"] = error
        window = refreshed()
        rawtrace, xlsxpress, demo, _ = window.application_buttons
        xlsxpress.click()
        answer(question(window), "Install")

        xlsxpress.click()
        assert not [box for box in window.findChildren(QtWidgets.QDialog) if box.isVisible()]
        assert xlsxpress.activity is Activity.CHANGING
        assert "installed, please wait" in xlsxpress.toolTip()
        assert menu_action(xlsxpress, "Details").isEnabled()
        assert image(xlsxpress.icon()) == drawn("XlsxPress", None, pale=True)
        assert not window.refresh_action.isEnabled()
        assert not menu_action(rawtrace, "Uninstall…").isEnabled()
        assert menu_action(rawtrace, "Details").isEnabled()
        rawtrace.click()
        wait_until(qt_application, lambda: rawtrace.activity is None)
        assert fake_launch[0] == ["RawTrace QC"]
        demo.click()
        busy = question(window)
        assert "busy" in dialog_text(busy)
        busy.close()

        refreshes = []
        monkeypatch.setattr(
            window, "_show_state", lambda state, show=window._show_state: (refreshes.append(state), show(state))
        )
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert calls == [("XlsxPress", Action.INSTALL)]
        assert len(refreshes) == 1
        assert not any(button.activity for button in window.application_buttons)
        assert menu_action(window.application_buttons[0], "Uninstall…").isEnabled()
        boxes = [box for box in window.findChildren(QtWidgets.QDialog) if box.isVisible()]
        assert window.done_notice.isVisible() is (error is None)
        if error is None:
            assert boxes == []
            assert window.done_notice.text() == "XlsxPress is installed"
        elif isinstance(error, UvError):
            [box] = boxes
            assert box.windowTitle() == "XlsxPress"
            assert str(error) in dialog_text(box)
            assert "Show log" in dialog_buttons(box)
        else:
            assert [TRY_AGAIN in dialog_text(box) for box in boxes] == [True]

    def test_operation_accepted_while_a_check_started_is_refused(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed
    ) -> None:
        fake_installed()
        calls, _ = fake_operation
        checks, outcome = fake_update
        window = refreshed()
        window.application_buttons[1].click()
        confirmation = question(window)
        release = threading.Event()
        outcome["wait"] = release
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(checks) == 2)

        answer(confirmation, "Install")

        assert "busy" in dialog_text(question(window))
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert calls == []

    def test_quit_during_an_operation_asks_first(
        self, qt_application, fake_installed, fake_operation, refreshed, monkeypatch
    ) -> None:
        fake_installed()
        _, outcome = fake_operation
        release = threading.Event()
        outcome["wait"] = release
        quits = []
        monkeypatch.setattr(QtWidgets.QApplication, "quit", lambda: quits.append(True))
        window = refreshed()
        window.application_buttons[1].click()
        answer(question(window), "Install")

        assert not window.close()
        answer(question(window), "Cancel")
        assert not window.close()
        answer(question(window), "Quit")

        assert quits == [True]
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)


class TestDetails:
    @pytest.mark.parametrize(
        ("tools", "broken", "button", "heading"),
        [
            ((), (), "Install", "Install RawTrace QC?"),
            ((), ("rawtrace-qc",), "Repair", "Repair RawTrace QC?"),
            ((tool("rawtrace-qc"),), (), "Reinstall", "Reinstall RawTrace QC?"),
            ((tool("rawtrace-qc", ("gui",)),), (), "Update to 2.0", "Update RawTrace QC to 2.0?"),
        ],
    )
    def test_button_opens_the_same_question_as_the_menu(
        self, fake_installed, fake_update, refreshed, tools, broken, button, heading
    ) -> None:
        fake_installed(*tools, broken=broken)
        fake_update[1]["updates"] = {"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}
        window = refreshed()

        menu_action(window.application_buttons[0], "Details").trigger()
        assert not any(is_filled(button) for button in dialog_buttons(question(window)).values())
        operation_button(question(window), button).click()

        assert heading in dialog_text(question(window))

    def test_open_window_follows_a_check_for_updates(
        self, qt_application, fake_installed, fake_update, refreshed
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        checks, outcome = fake_update
        window = refreshed()
        outcome.update(updates={"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}, wait=(first := threading.Event()))
        menu_action(window.application_buttons[0], "Details").trigger()
        dialog = question(window)
        assert operation_button(dialog, "") is None

        window._check_timer.timeout.emit()
        first.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert operation_button(dialog, "Update to 2.0").isEnabled()
        outcome["wait"] = second = threading.Event()
        window._check_timer.timeout.emit()
        assert not operation_button(dialog, "Update to 2.0").isEnabled()
        second.set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert len(checks) == 3
        assert operation_button(dialog, "Update to 2.0").isEnabled()

    def test_open_window_grows_with_its_texts(self, qt_application, fake_installed, refreshed) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        window = refreshed()
        menu_action(window.application_buttons[0], "Details").trigger()
        dialog = question(window)
        qt_application.processEvents()
        height = dialog.height()

        fake_installed(tool("rawtrace-qc"))
        refreshed()

        assert "differently" in dialog_text(dialog)
        assert dialog.height() == dialog.layout().totalHeightForWidth(dialog.width()) > height

    def test_copy_gives_the_state_and_the_definition(self, qt_application, fake_installed, refreshed) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        window = refreshed()
        menu_action(window.application_buttons[0], "Details").trigger()

        QtTest.QTest.keySequence(question(window), QtGui.QKeySequence.StandardKey.Copy)

        text = qt_application.clipboard().text()
        assert "Version 1.0 installed" in text
        assert text.count("rawtrace-qc, from PyPI") == 1
        assert "Package ID" not in text


class TestOtherTools:
    def test_page_lists_tools_that_no_definition_uses(self, fake_installed, refreshed) -> None:
        git_tool = replace(tool("git-tool"), requirement=GitRequirement("https://example.org/lab/tool", "v1.0"))
        fake_installed(tool("rawtrace-qc", ("gui",)), tool("ruff"), git_tool, broken=("cowsay",))

        page = refreshed().settings_window.tools

        assert list(page.uninstall_buttons) == ["ruff", "git-tool", "cowsay"]
        [_, ruff, git_row, cowsay] = [page_text(row) for row in page.findChildren(CardRow)]
        assert "ruff 1.0" in ruff
        assert "git-tool v1.0" in git_row
        assert "damaged" in cowsay
        assert "damaged" not in ruff

    @pytest.mark.parametrize(("error", "text"), [(None, "None."), (UV_PROBLEM, "Unknown")])
    def test_page_says_why_it_lists_no_tools(self, fake_installed, refreshed, error, text) -> None:
        fake_installed(error=error)

        page = refreshed().settings_window.tools

        assert page.uninstall_buttons == {}
        assert text in page_text(page)

    @pytest.mark.parametrize(("name", "accept"), [("ruff", True), ("cowsay", True), ("ruff", False)])
    def test_uninstall_asks_first_and_blocks_other_operations(
        self, qt_application, fake_installed, fake_operation, refreshed, name, accept
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)), tool("ruff"), broken=("cowsay",))
        calls, outcome = fake_operation
        release = threading.Event()
        outcome["wait"] = release
        window = refreshed()

        page = window.settings_window.tools
        page.uninstall_buttons[name].click()
        box = question(window)
        assert name in dialog_text(box)
        assert dialog_buttons(box)["Cancel"].isDefault()
        answer(box, "Uninstall" if accept else "Cancel")

        busy = accept
        assert window.refresh_action.isEnabled() is not busy
        assert page.uninstall_buttons[name].isEnabled() is not busy
        assert menu_action(window.application_buttons[0], "Uninstall…").isEnabled() is not busy
        assert window.application_buttons[0].isEnabled()
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert calls == ([(name, Action.UNINSTALL)] if accept else [])
        assert window.done_notice.isVisible() is accept

    def test_tool_running_through_its_python_is_not_uninstalled(
        self, qt_application, fake_installed, refreshed, monkeypatch
    ) -> None:
        fake_installed(tool("ruff"))
        python = Path("tools") / "ruff" / "Scripts" / "pythonw.exe"
        uv_calls = []
        monkeypatch.setattr("perutzms_launcher.uv.run_uv", lambda *args, **_: uv_calls.append(args))
        monkeypatch.setattr("perutzms_launcher.system.is_in_use", lambda path: path == python)
        window = refreshed()

        window.settings_window.tools.uninstall_buttons["ruff"].click()
        answer(question(window), "Uninstall")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert uv_calls == []
        (box,) = window.findChildren(QtWidgets.QDialog)
        assert "Close the tool" in dialog_text(box)


CHANGELOG = b"""# Changelog

## [2.0] - 2026-02-02

- New [strip](https://example.org/strip) and [file](file:///C:/file.txt).

## [1.0] - 2026-01-01

- First release.
"""


def launcher_update() -> InstalledTool:
    return replace(tool("perutzms-launcher"), latest="2.0")


class TestSelfUpdate:
    def test_card_dot_and_menu_entry_follow_the_result_of_the_check(
        self, qt_application, fake_installed, fake_update, refreshed, window
    ) -> None:
        fake_installed()
        calls, outcome = fake_update
        outcome["launcher"] = launcher_update()
        window.show()
        refreshed()

        assert len(calls) == 1
        assert window.update_card.isVisible()
        assert window.update_card.text() == "Launcher 2.0 is ready\nYou have 1.0"
        assert "2.0" in window.menu_button.toolTip()
        assert "2.0" in window.menu_button.accessibleName()
        assert window.update_launcher_action.isVisible()
        assert "2.0" in window.update_launcher_action.text()

        outcome.update(launcher=None, launcher_failed=True)
        window.refresh_action.trigger()
        wait_until(qt_application, lambda: len(calls) == 2 and window.refresh_action.isEnabled())

        assert window.update_card.isVisible()
        assert message_texts(window) == []
        with_dot = window.menu_button.grab().toImage()

        outcome["launcher_failed"] = False
        window.refresh_action.trigger()
        wait_until(qt_application, lambda: len(calls) == 3 and window.refresh_action.isEnabled())

        assert not window.update_card.isVisible()
        assert window.menu_button.accessibleName() == "Menu"
        assert window.menu_button.grab().toImage() != with_dot
        assert not window.update_launcher_action.isVisible()

    @pytest.mark.parametrize("answered_in", ["card", "question"])
    def test_later_leaves_only_the_dot_for_that_version_also_after_a_restart(
        self, qt_application, fake_installed, fake_update, refreshed, window, monkeypatch, answered_in
    ) -> None:
        fake_installed()
        calls, outcome = fake_update
        outcome["launcher"] = launcher_update()
        monkeypatch.setattr("perutzms_launcher.ui.window.download_new_entries", lambda _running, _offered: "")
        window.show()
        refreshed()

        if answered_in == "card":
            window.update_card.later_button.click()
        else:
            window.update_card.changes_button.click()
            assert not window.update_card.isVisible()
            answer(question(window), "Not now")

        assert not window.update_card.isVisible()
        assert "2.0" in window.menu_button.toolTip()

        restarted = StripWindow(load_settings())
        restarted.show()
        restarted.refresh()
        wait_until(qt_application, restarted.refresh_action.isEnabled)
        assert not restarted.update_card.isVisible()
        assert "2.0" in restarted.menu_button.toolTip()

        outcome["launcher"] = replace(launcher_update(), latest="3.0")
        restarted.refresh_action.trigger()
        wait_until(qt_application, lambda: len(calls) == 3 and restarted.refresh_action.isEnabled())
        assert restarted.update_card.isVisible()
        shiboken6.delete(restarted)

    def test_card_waits_for_the_first_start_message(self, fake_installed, fake_update, refreshed, window) -> None:
        fake_installed()
        fake_update[1]["launcher"] = launcher_update()
        window.show()
        window.explain_first_start()
        refreshed()
        assert not window.update_card.isVisible()

        answer(question(window), "OK")

        assert window.update_card.isVisible()

    @pytest.mark.parametrize("placement", list(Placement))
    def test_card_lies_beside_the_strip_and_follows_it(
        self, qt_application, fake_installed, fake_update, refreshed, window, placement
    ) -> None:
        fake_installed()
        fake_update[1]["launcher"] = launcher_update()
        window.show()
        refreshed()
        window.choose_placement(placement)
        if placement == Placement.WINDOW:
            window.move(window.screen().availableGeometry().topLeft())
        qt_application.processEvents()

        card = window.update_card.frameGeometry()
        reach = window_module._FLYOUT_GAP + 1
        assert window.update_card.isVisible()
        assert window.screen().availableGeometry().contains(card)
        assert not card.intersects(window.frameGeometry())
        assert card.adjusted(-reach, -reach, reach, reach).intersects(window.frameGeometry())

    def test_card_hides_with_an_auto_hidden_strip_unless_the_mouse_is_on_it(
        self, qt_application, fake_installed, fake_update, manual_hide_timer, monkeypatch
    ) -> None:
        # The offscreen platform activates every window that is shown.
        monkeypatch.setattr(StripWindow, "isActiveWindow", lambda _self: False)
        fake_installed()
        fake_update[1]["launcher"] = launcher_update()
        window = StripWindow(Settings(placement=Placement.LEFT, behaviour=Behaviour.AUTO_HIDE))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert window.update_card.isVisible()
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        assert not window.update_card.isVisible()

        point = QtCore.QPointF(1, 1)
        enter = QtGui.QEnterEvent(point, point, point)
        leave = QtCore.QEvent(QtCore.QEvent.Type.Leave)
        QtWidgets.QApplication.sendEvent(window, enter)
        assert window.update_card.isVisible()
        card = window.update_card
        for first, second in (
            ((card, enter), (window, leave)),
            ((window, enter), (card, leave)),
            ((window, leave), (card, enter)),
        ):
            QtWidgets.QApplication.sendEvent(*first)
            QtWidgets.QApplication.sendEvent(*second)
            assert not window._hide_timer.isActive()

        window.update_card.later_button.click()
        fire_hide_timer(window)
        assert not window.mask().isEmpty()
        shiboken6.delete(window)

    @pytest.mark.parametrize("error", [None, LaunchError("could not start", output_path=None)])
    def test_click_asks_then_starts_the_helper_and_quits(
        self, fake_installed, fake_update, refreshed, monkeypatch, error
    ) -> None:
        fake_installed()
        _, outcome = fake_update
        outcome["launcher"] = launcher_update()
        started: list[InstalledTool] = []
        quits: list[bool] = []

        def start_update(update: InstalledTool) -> None:
            started.append(update)
            if error is not None:
                raise error

        monkeypatch.setattr("perutzms_launcher.ui.window.start_update", start_update)
        monkeypatch.setattr("perutzms_launcher.ui.window.download_new_entries", lambda _running, _offered: "")
        monkeypatch.setattr(QtWidgets.QApplication, "quit", lambda: quits.append(True))
        window = refreshed()

        window.update_launcher_action.trigger()
        dialog = question(window)
        assert "2.0" in dialog_text(dialog)
        answer(dialog, "Update now")

        assert started == [outcome["launcher"]]
        assert quits == ([True] if error is None else [])
        assert any("could not start" in text for text in message_texts(window)) is (error is not None)

    def test_update_accepted_while_a_check_started_is_refused(
        self, qt_application, fake_installed, fake_update, refreshed, monkeypatch
    ) -> None:
        fake_installed()
        checks, outcome = fake_update
        outcome["launcher"] = launcher_update()
        started: list[InstalledTool] = []
        monkeypatch.setattr("perutzms_launcher.ui.window.start_update", started.append)
        monkeypatch.setattr("perutzms_launcher.ui.window.download_new_entries", lambda _running, _offered: "")
        window = refreshed()
        window.update_launcher_action.trigger()
        confirmation = question(window)
        release = threading.Event()
        outcome["wait"] = release
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(checks) == 2)

        answer(confirmation, "Update now")

        assert "busy" in dialog_text(question(window))
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert started == []

    @pytest.mark.parametrize(
        ("content", "expected", "links"),
        [
            (CHANGELOG, "New strip", ["https://example.org/strip"]),
            (b"# Changelog\n", "does not list", [RELEASES_URL]),
            (OSError("no network"), "could not be loaded", [RELEASES_URL]),
        ],
        ids=["entries", "no-entry", "no-network"],
    )
    def test_question_shows_what_is_new_and_opens_only_web_links(
        self, qt_application, fake_installed, fake_update, refreshed, serve, opened_urls, content, expected, links
    ) -> None:
        fake_installed()
        fake_update[1]["launcher"] = launcher_update()
        requested = serve(content)
        window = refreshed()

        window.update_launcher_action.trigger()
        dialog = question(window)
        browser = dialog.findChild(QtWidgets.QTextBrowser)
        wait_until(qt_application, lambda: expected in browser.toPlainText())

        assert requested == [CHANGELOG_ADDRESS]
        assert browser.accessibleName() == "Changelog"
        assert "First release" not in browser.toPlainText()
        for link in (*links, "file:///C:/file.txt"):
            browser.anchorClicked.emit(QtCore.QUrl(link))
        assert opened_urls == links
        assert expected in browser.toPlainText()

    @pytest.mark.parametrize("button", ["Update now", "Not now"])
    def test_answer_while_the_changes_load_does_not_wait_for_them(
        self, qt_application, fake_installed, fake_update, refreshed, monkeypatch, button
    ) -> None:
        fake_installed()
        fake_update[1]["launcher"] = launcher_update()
        started: list[InstalledTool] = []
        errors: list[object] = []
        loading, release, finished = threading.Event(), threading.Event(), threading.Event()

        def download_new_entries(running: str, offered: str) -> str:
            loading.set()
            release.wait(5)
            finished.set()
            return "Late entry"

        monkeypatch.setattr("perutzms_launcher.ui.window.download_new_entries", download_new_entries)
        monkeypatch.setattr("perutzms_launcher.ui.window.start_update", started.append)
        monkeypatch.setattr(QtWidgets.QApplication, "quit", lambda: None)
        monkeypatch.setattr(sys, "excepthook", lambda *error: errors.append(error))
        window = refreshed()
        window.update_launcher_action.trigger()
        dialog = question(window)
        assert loading.wait(5)

        answer(dialog, button)

        assert len(started) == (button == "Update now")
        assert QtCore.QThreadPool.globalInstance().waitForDone(1000)
        assert not finished.is_set()
        wait_until(qt_application, lambda: not shiboken6.isValid(dialog))
        release.set()
        assert finished.wait(5)
        time.sleep(0.05)
        qt_application.processEvents()
        assert errors == []

    def test_no_check_or_update_while_an_operation_runs(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed, window
    ) -> None:
        fake_installed()
        release = threading.Event()
        fake_operation[1]["wait"] = release
        calls, outcome = fake_update
        outcome["launcher"] = launcher_update()
        window.show()
        refreshed()
        window.application_buttons[1].click()
        answer(question(window), "Install")

        window._check_timer.timeout.emit()
        time.sleep(0.2)
        qt_application.processEvents()
        assert len(calls) == 1
        assert not window.update_card.isVisible()
        assert not window.update_launcher_action.isEnabled()
        release.set()
        wait_until(qt_application, lambda: len(calls) == 2 and window.refresh_action.isEnabled())

        assert window.update_launcher_action.isEnabled()
        assert window.done_notice.isVisible()
        assert not window.update_card.isVisible()
        window._done_timer.timeout.emit()
        assert window.update_card.isVisible()


class TestToolUpdates:
    def test_badge_appears_after_a_check_and_goes_after_an_update(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        calls, outcome = fake_update
        outcome["updates"] = {"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}
        window = refreshed()
        button = window.application_buttons[0]

        assert calls == [["rawtrace-qc", "xlsxpress"]]
        window = refreshed()
        button = window.application_buttons[0]
        assert len(calls) == 1
        assert image(button.icon()) == drawn("RawTrace QC", Badge.UPDATE)
        assert "Version 2.0 is available, you have 1.0" in button.toolTip()

        menu_action(button, "Update to 2.0…").trigger()
        box = question(window)
        assert "2.0" in dialog_text(box)
        fake_installed(tool("rawtrace-qc", ("gui",), version="2.0"))
        answer(box, "Update")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert fake_operation[0] == [("RawTrace QC", Action.UPDATE)]
        button = window.application_buttons[0]
        assert image(button.icon()) == drawn("RawTrace QC", None)

    def test_check_keeps_the_strip_busy_and_the_menu_shows_its_status(
        self, qt_application, fake_installed, fake_update, window
    ) -> None:
        fake_installed()
        calls, outcome = fake_update
        release = threading.Event()
        outcome.update(wait=release, failed=("rawtrace-qc",))

        window.refresh()
        wait_until(qt_application, lambda: len(calls) == 1)
        window.menu.aboutToShow.emit()
        assert not window.refresh_action.isEnabled()
        assert window.menu_header.text() == f"{TITLE} {__version__}"
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        window.menu.aboutToShow.emit()

        assert "Update check failed" in window.menu_header.text()

    def test_update_of_a_package_following_tags_applies_its_definition(
        self, fake_installed, refreshed, user_config_directory
    ) -> None:
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        (definitions / "git.toml").write_text(
            "[packages.xlsxpress]\nsource = 'git'\nurl = 'https://example.org/lab/xlsxpress'\n", encoding="utf-8"
        )
        fake_installed(tool("xlsxpress"))
        window = refreshed()

        menu_action(window.application_buttons[1], "Update…").trigger()

        details = dialog_text(question(window))
        assert "installs it again as defined" in details
        assert '"Reinstall" instead' not in details

    @pytest.mark.parametrize(
        ("failing", "message"),
        [
            (["Demo"], "\nDemo could not be updated\nThe other tools were updated.\nIt is in use."),
            (
                ["RawTrace QC", "Demo"],
                "\nRawTrace QC and Demo could not be updated\nRawTrace QC: It is in use.\n\nDemo: It is in use.",
            ),
        ],
    )
    def test_update_all_updates_one_application_per_package_and_reports_failures(
        self,
        qt_application,
        fake_installed,
        fake_operation,
        fake_update,
        refreshed,
        demo_definition,
        failing,
        message,
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)), tool("demo-tool"))
        calls, outcome = fake_operation
        release = threading.Event()
        outcome.update(
            error=UvError("It is in use.", command=["uv"], returncode=1, stdout="", stderr=""),
            failing=failing,
            wait=release,
        )
        window = refreshed()
        assert not window.update_all_action.isEnabled()

        fake_update[1]["updates"] = {
            "rawtrace-qc": PackageUpdate(Source.PYPI, "2.0"),
            "demo": PackageUpdate(Source.PYPI, "2.0"),
        }
        window.refresh_action.trigger()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert window.update_all_action.isEnabled()
        assert window.update_all_action.text() == "Update all tools…\t2"
        window.update_all_action.trigger()
        box = question(window)
        assert "RawTrace QC to 2.0\nDemo to 2.0" in dialog_text(box)
        answer(box, "Update all")
        wait_until(qt_application, lambda: len(calls) == 1)
        assert not window.refresh_action.isEnabled()
        assert all(button.activity is Activity.CHANGING for button in window.application_buttons[:4:2])
        assert not menu_action(window.application_buttons[0], "Start").isEnabled()
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert calls == [("RawTrace QC", Action.UPDATE), ("Demo", Action.UPDATE)]
        failure = question(window)
        assert message in dialog_text(failure)
        assert "Show log" in dialog_buttons(failure)

    def test_update_all_with_one_update_asks_like_a_single_update(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed, monkeypatch
    ) -> None:
        current = [tool("rawtrace-qc", ("gui",))]
        monkeypatch.setattr(
            "perutzms_launcher.strip.read_installed_tools",
            lambda: InstalledTools(tools={t.name: t for t in current}, broken=()),
        )
        calls, _outcome = fake_operation
        original_run = strip.run_operation

        def run_and_update(application: strip.StripApplication, action: Action, cooldowns: Cooldowns) -> None:
            original_run(application, action, cooldowns)
            current[:] = [replace(tool("rawtrace-qc", ("gui",)), version="2.0")]

        monkeypatch.setattr("perutzms_launcher.strip.run_operation", run_and_update)
        fake_update[1]["updates"] = {"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}
        window = refreshed()
        assert window.update_all_action.text() == "Update all tools…\t1"

        window.update_all_action.trigger()
        box = question(window)
        assert "2.0" in dialog_text(box)
        answer(box, "Update")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert calls == [("RawTrace QC", Action.UPDATE)]
        assert window.done_notice.isVisible()
        assert window.done_notice.text() == "RawTrace QC is now version 2.0"

    def test_information_shows_git_release_tag_as_installed_version(
        self, fake_installed, refreshed, user_config_directory
    ) -> None:
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        (definitions / "git.toml").write_text(
            "[packages.xlsxpress]\nsource = 'git'\nurl = 'https://example.org/lab/xlsxpress'\n", encoding="utf-8"
        )
        fake_installed(
            replace(
                tool("xlsxpress"),
                version="6.0",
                requirement=GitRequirement("https://example.org/lab/xlsxpress", "v6.0"),
            )
        )
        window = refreshed()

        menu_action(window.application_buttons[1], "Details").trigger()

        assert "Version v6.0 installed" in dialog_text(question(window))

    @pytest.mark.parametrize(
        ("new_version", "refresh_error", "expected"),
        [
            ("2.1", None, "RawTrace QC is now version 2.1"),
            ("1.0", None, "RawTrace QC is up to date"),
            (None, RuntimeError("boom"), "RawTrace QC is up to date"),
        ],
        ids=["updated-to-newer-version", "unchanged", "refresh-failed"],
    )
    def test_update_done_notice_names_installed_version_from_refresh(
        self,
        qt_application,
        fake_installed,
        fake_operation,
        fake_update,
        refreshed,
        monkeypatch,
        new_version,
        refresh_error,
        expected,
    ) -> None:
        current = [tool("rawtrace-qc", ("gui",))]
        fail_refresh = [False]
        original_refresh = strip.refresh

        def read_current() -> InstalledTools:
            return InstalledTools(tools={t.name: t for t in current}, broken=())

        def maybe_failing_refresh() -> strip.StripState:
            if fail_refresh[0] and refresh_error is not None:
                raise refresh_error
            return original_refresh()

        monkeypatch.setattr("perutzms_launcher.strip.read_installed_tools", read_current)
        monkeypatch.setattr(strip, "refresh", maybe_failing_refresh)
        fake_update[1]["updates"] = {"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}
        window = refreshed()
        original_run = strip.run_operation

        def run_and_change(application: strip.StripApplication, action: Action, cooldowns: Cooldowns) -> None:
            original_run(application, action, cooldowns)
            if refresh_error is not None:
                fail_refresh[0] = True
            elif new_version is not None:
                current[:] = [replace(tool("rawtrace-qc", ("gui",)), version=new_version)]

        monkeypatch.setattr("perutzms_launcher.ui.window.run_operation", run_and_change)
        menu_action(window.application_buttons[0], "Update to 2.0…").trigger()
        box = question(window)
        assert "2.0" in dialog_text(box)
        answer(box, "Update")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert window.done_notice.isVisible()
        assert window.done_notice.text() == expected

    def test_update_all_done_notice_names_multiple_tools_without_versions(
        self, qt_application, fake_installed, fake_operation, fake_update, refreshed, demo_definition
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)), tool("demo-tool"))
        fake_update[1]["updates"] = {
            "rawtrace-qc": PackageUpdate(Source.PYPI, "2.0"),
            "demo": PackageUpdate(Source.PYPI, "2.0"),
        }
        window = refreshed()

        window.update_all_action.trigger()
        answer(question(window), "Update all")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert window.done_notice.isVisible()
        assert window.done_notice.text() == "RawTrace QC and Demo were updated"


LAUNCHER_EXECUTABLE = Path("bin") / "perutzms-launcher.exe"


@pytest.fixture
def fake_autostart(monkeypatch: pytest.MonkeyPatch, fake_installed):
    """Run as the installed launcher, with a fake registry value for autostart."""
    fake_installed(replace(tool("perutzms-launcher"), executables={"perutzms-launcher": LAUNCHER_EXECUTABLE}))
    registry: dict[str, object] = {}

    def enable(executable: Path) -> None:
        if "error" in registry:
            raise registry["error"]
        registry["value"] = executable

    def disable() -> None:
        if "error" in registry:
            raise registry["error"]
        registry.pop("value", None)

    monkeypatch.setattr("perutzms_launcher.ui.window.enable_autostart", enable)
    monkeypatch.setattr("perutzms_launcher.ui.window.disable_autostart", disable)
    monkeypatch.setattr("perutzms_launcher.ui.window.autostart_enabled", lambda: "value" in registry)
    monkeypatch.setattr("perutzms_launcher.strip.autostart_available", lambda: True)
    monkeypatch.setattr(
        "perutzms_launcher.strip.running_launcher", lambda installed: installed.tools.get("perutzms-launcher")
    )
    return registry


class TestAutostart:
    @pytest.mark.parametrize("enabled", [False, True])
    def test_check_box_shows_and_switches_autostart(self, fake_autostart, refreshed, enabled) -> None:
        if enabled:
            fake_autostart["value"] = LAUNCHER_EXECUTABLE
        box = refreshed().settings_window.general.autostart_box

        assert box.isEnabled()
        assert box.isChecked() is enabled

        box.click()

        assert box.isChecked() is not enabled
        assert fake_autostart.get("value") == (None if enabled else LAUNCHER_EXECUTABLE)

    def test_failure_shows_its_message_and_keeps_the_check_box_unchanged(self, fake_autostart, refreshed) -> None:
        fake_autostart["error"] = AutostartError("cannot write")
        window = refreshed()

        window.settings_window.general.autostart_box.click()

        assert not window.settings_window.general.autostart_box.isChecked()
        [message] = message_texts(window)
        assert "cannot write" in message

    def test_check_box_is_disabled_with_a_reason_without_an_executable_to_start(
        self, fake_autostart, refreshed, monkeypatch
    ) -> None:
        monkeypatch.setattr("perutzms_launcher.strip.running_launcher", lambda installed: None)

        window = refreshed()

        page = window.settings_window.general
        assert not page.autostart_box.isEnabled()
        assert window._state.autostart_problem in [label.text() for label in page.findChildren(QtWidgets.QLabel)]

    def test_opening_the_settings_window_shows_a_change_from_outside(self, fake_autostart, refreshed) -> None:
        window = refreshed()
        fake_autostart["value"] = LAUNCHER_EXECUTABLE

        window.settings_action.trigger()

        assert window.settings_window.general.autostart_box.isChecked()


class TestCooldowns:
    @pytest.fixture
    def page(self, fake_installed, refreshed) -> QtWidgets.QWidget:
        path = accepted_default_configuration_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEMO_DEFINITION + "[cooldowns]\ndemo-tool = 2\n", encoding="utf-8")
        fake_installed(tool("demo-tool"))
        window = refreshed()
        window._settings = replace(window._settings, package_cooldowns={"demo-lib": 0, "demo-tool": 5})
        open_page(window, window.settings_window.cooldowns)
        return window.settings_window.cooldowns

    @pytest.mark.parametrize("leave", ["other page", "close", "quit"])
    def test_changes_count_when_the_user_leaves_the_page(
        self, qt_application, fake_update, page, window, leave
    ) -> None:
        checks, outcome = fake_update
        before = len(checks)

        page.package_rows["perutzms-launcher"].days.setValue(3)
        page.package_rows["demo-tool"].button.click()
        page.package_rows["demo-lib"].button.click()
        page.uv_box.setChecked(True)
        assert load_settings() == Settings()
        if leave == "other page":
            window.settings_window.findChild(QtWidgets.QListWidget).setCurrentRow(0)
        elif leave == "close":
            window.settings_window.close()
        else:
            window.close()

        assert load_settings() == Settings(cooldown=None, package_cooldowns={"perutzms-launcher": 3})
        if leave == "quit":
            qt_application.processEvents()
            assert len(checks) == before
        else:
            wait_until(qt_application, lambda: len(checks) == before + 1 and window.refresh_action.isEnabled())
            assert outcome["cooldowns"] == Cooldowns(None, {"perutzms-launcher": 3, "demo-tool": 2})

    def test_leaving_the_page_without_a_change_saves_nothing(self, fake_installed, fake_update, refreshed) -> None:
        fake_installed()
        window = refreshed()
        page = window.settings_window.cooldowns
        open_page(window, page)
        shown = page.general_row.days.value()

        window.settings_window.close()

        assert shown == 7
        assert window._settings == Settings()
        assert len(fake_update[0]) == 1

    def test_rows_offer_a_reset_only_for_changes_and_warn_at_0_days(self, page) -> None:
        rows = {"general": page.general_row, **page.package_rows}

        assert {name: row.button.text() for name, row in rows.items() if row.button.isVisible()} == {
            "demo-lib": "Remove",
            "demo-tool": "Reset to 2",
        }
        assert [name for name, row in rows.items() if row.warning.isVisible()] == ["demo-lib"]
        page.general_row.days.setValue(0)
        assert page.general_row.warning.isVisible()
        page.general_row.button.click()
        assert page.general_row.days.value() == 7
        assert not page.general_row.warning.isVisible()

    @pytest.mark.parametrize(("name", "added"), [("pending", {"pending": 1}), ("no name", {})])
    def test_enter_adds_a_package_and_leaving_adds_only_a_valid_name(self, page, window, name, added) -> None:
        page.name_field.setText("Added_By.Enter")
        QtTest.QTest.keyClick(page.name_field, QtCore.Qt.Key.Key_Return)
        assert page.name_field.text() == ""
        page.name_field.setText(name)
        window.settings_window.close()

        assert load_settings().package_cooldowns == {"demo-lib": 0, "demo-tool": 5, "added-by-enter": 1, **added}
        assert page.name_field.text() == ("" if added else name)
        assert page.problem_label.isHidden() is bool(added)

    def test_refresh_keeps_changes_that_do_not_count_yet(self, page, refreshed) -> None:
        page.general_row.days.setValue(30)
        accepted_default_configuration_path().write_text(
            DEMO_DEFINITION + "[cooldowns]\ndemo-tool = 4\n", encoding="utf-8"
        )

        refreshed()

        assert page.general_row.days.value() == 30
        assert page.package_rows["demo-tool"].button.text() == "Reset to 4"

    def test_changed_cooldowns_of_the_list_of_tools_start_a_check(self, fake_installed, fake_update, refreshed) -> None:
        fake_installed()
        refreshed()
        path = accepted_default_configuration_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEMO_DEFINITION + "[cooldowns]\ndemo-tool = 2\n", encoding="utf-8")

        refreshed()

        calls, outcome = fake_update
        assert len(calls) == 2
        assert outcome["cooldowns"].packages["demo-tool"] == 2

    def test_change_during_a_check_forgets_updates_and_checks_again(
        self, qt_application, fake_installed, monkeypatch: pytest.MonkeyPatch, refreshed
    ) -> None:
        generals: list[int | None] = []
        release = threading.Event()
        release.set()

        def check_for_updates(_statuses, _address: str, cooldowns: Cooldowns) -> UpdateCheck:
            generals.append(cooldowns.general)
            release.wait(5)
            if cooldowns.general == 30:
                return UpdateCheck(updates={}, failed=("rawtrace-qc",), launcher=None, launcher_failed=True)
            updates = {"rawtrace-qc": PackageUpdate(Source.PYPI, "2.0")}
            return UpdateCheck(updates=updates, failed=(), launcher=launcher_update(), launcher_failed=False)

        def offers_update() -> bool:
            return window.update_launcher_action.isVisible() or "2.0" in window.application_buttons[0].toolTip()

        monkeypatch.setattr("perutzms_launcher.ui.window.check_for_updates", check_for_updates)
        fake_installed(tool("rawtrace-qc", ("gui",)))
        window = refreshed()
        assert offers_update()
        release.clear()
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(generals) == 2)

        page = window.settings_window.cooldowns
        open_page(window, page)
        page.general_row.days.setValue(30)
        window.settings_window.close()
        assert not offers_update()
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert generals == [7, 7, 30]
        assert not offers_update()


class TestRunInBackground:
    def test_outcome_is_dropped_when_the_parent_is_deleted_first(self, qt_application, monkeypatch) -> None:
        parent = QtCore.QObject()
        release = threading.Event()
        outcomes = []
        monkeypatch.setattr(sys, "excepthook", lambda *error: outcomes.append(error))
        run_in_background(parent, release.wait, outcomes.append, outcomes.append)

        shiboken6.delete(parent)
        release.set()
        QtCore.QThreadPool.globalInstance().waitForDone()
        qt_application.processEvents()

        assert outcomes == []


DEMO_CHANGE = ToolChange("<b>Demo</b>", "demo", ChangeKind.NEW, "Starts <i>demo</i>.")

NEW_CONFIGURATION = DownloadedConfiguration(
    "https://example.org/configuration.toml",
    DEMO_DEFINITION.encode(),
    True,
    ConfigurationChanges(True, (DEMO_CHANGE,)),
)


NAMES_CHANGED = replace(NEW_CONFIGURATION, changes=ConfigurationChanges(False, (DEMO_CHANGE,)))


class TestIconDownload:
    def test_runs_once_after_each_check_and_leaves_the_strip_usable(
        self, qt_application, fake_installed, fake_update, refreshed, icon_downloads
    ) -> None:
        fake_installed()
        calls, outcome = icon_downloads
        release = outcome["wait"] = threading.Event()

        window = refreshed()
        wait_until(qt_application, lambda: len(calls) == 1)
        assert window.refresh_action.isEnabled()
        refreshed()
        assert len(calls) == 1
        window._check_timer.timeout.emit()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert len(calls) == 1
        release.set()
        wait_until(qt_application, lambda: len(calls) == 2)

        assert calls == [["RawTrace QC", "XlsxPress"]] * 2

    @pytest.mark.parametrize("confirm", [True, False])
    def test_includes_the_tools_of_a_new_list(
        self, qt_application, fake_installed, fake_update, refreshed, icon_downloads, confirm
    ) -> None:
        fake_installed()
        fake_update[1]["configuration"] = NEW_CONFIGURATION if confirm else NAMES_CHANGED
        window = refreshed()
        if confirm:
            window.configuration_notice.click()
            answer(question(window), "Accept changes")

        wait_until(qt_application, lambda: ["Demo", "Demo CLI"] in icon_downloads[0])

    def test_new_picture_appears_everywhere_and_follows_the_mode_of_windows(
        self, qt_application, monkeypatch, fake_installed, refreshed, icon_downloads, user_config_directory
    ) -> None:
        addresses = {"icon": "https://example.org/red.png", "icon_dark": "https://example.org/blue.png"}
        definitions = user_config_directory / "definitions"
        definitions.mkdir(parents=True)
        fields = "\n".join(f"{field} = '{address}'" for field, address in addresses.items())
        (definitions / "icons.toml").write_text(
            f"[packages.rawtrace-qc.applications.gui]\n{fields}\n", encoding="utf-8"
        )
        monkeypatch.setattr(icons_module, "current_colors", lambda: LIGHT)
        fake_installed()
        release = icon_downloads[1]["wait"] = threading.Event()
        window = refreshed()
        button = window.application_buttons[0]
        menu_action(button, "Details").trigger()
        button.click()
        [header] = [action for action in button.actions() if isinstance(action, MenuHeader)]

        def colors() -> list[str]:
            widgets = [header.defaultWidget(), *(d for d in window.findChildren(QtWidgets.QDialog) if d.isVisible())]
            pictures = []
            for widget in widgets:
                [label] = [label for label in widget.findChildren(QtWidgets.QLabel) if not label.pixmap().isNull()]
                pictures.append(label.pixmap().toImage())
            return [picture.pixelColor(picture.width() // 4, picture.height() // 2).name() for picture in pictures]

        red, blue = (QtGui.QImage(256, 256, QtGui.QImage.Format.Format_RGB32) for _ in range(2))
        for address, picture, color in zip(addresses.values(), (red, blue), ("red", "blue"), strict=True):
            picture.fill(QtGui.QColor(color))
            icon_path(address).parent.mkdir(exist_ok=True)
            picture.save(str(icon_path(address)))
        assert "#ff0000" not in colors()
        release.set()
        wait_until(qt_application, lambda: "#ff0000" in colors())
        assert colors() == ["#ff0000"] * 3
        assert image(button.icon()) == image(application_icon(red, Badge.NOT_INSTALLED))
        monkeypatch.setattr(icons_module, "current_colors", lambda: DARK)
        qt_application.styleHints().colorSchemeChanged.emit(QtCore.Qt.ColorScheme.Dark)

        assert colors() == ["#0000ff"] * 3
        assert image(button.icon()) == image(application_icon(blue, Badge.NOT_INSTALLED))

    def test_open_details_show_the_icon_of_a_changed_definition(
        self, fake_installed, refreshed, user_config_directory
    ) -> None:
        fake_installed()
        window = refreshed()
        menu_action(window.application_buttons[0], "Details").trigger()
        address = "https://example.org/red.png"
        red = QtGui.QImage(256, 256, QtGui.QImage.Format.Format_RGB32)
        red.fill(QtGui.QColor("red"))
        icon_path(address).parent.mkdir(parents=True)
        red.save(str(icon_path(address)))
        definitions = user_config_directory / "definitions"
        definitions.mkdir()
        (definitions / "icon.toml").write_text(
            f"[packages.rawtrace-qc.applications.gui]\nicon = '{address}'\n", encoding="utf-8"
        )

        refreshed()

        pictures = [label.pixmap().toImage() for label in question(window).findChildren(QtWidgets.QLabel)]
        assert image(application_icon(red, None)) in pictures

    def test_unexpected_error_is_logged_and_not_shown(
        self, qt_application, fake_installed, refreshed, icon_downloads, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake_installed()
        icon_downloads[1]["error"] = RuntimeError("bug")

        window = refreshed()
        wait_until(qt_application, lambda: "bug" in caplog.text)

        assert message_texts(window) == []


class TestDefaultConfiguration:
    @pytest.mark.parametrize("accept", [True, False])
    def test_notice_shows_the_changes_and_accepting_applies_them(
        self, qt_application, fake_installed, fake_update, refreshed, accept
    ) -> None:
        fake_installed()
        calls, outcome = fake_update
        outcome["configuration"] = NEW_CONFIGURATION
        window = refreshed()
        assert window.configuration_notice.isVisibleTo(window)

        window.configuration_notice.click()
        dialog = question(window)
        assert NEW_CONFIGURATION.address in dialog_text(dialog)
        assert "<b>Demo</b>" in dialog_text(dialog)
        assert all(
            label.textFormat() == QtCore.Qt.TextFormat.PlainText
            for label in dialog.findChildren(QtWidgets.QLabel)
            if label.text()
        )
        answer(dialog, "Accept changes" if accept else "Not now")
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert window.configuration_notice.isVisibleTo(window) is not accept
        assert accepted_default_configuration_path().is_file() is accept
        names = [button.accessibleName() for button in window.application_buttons]
        assert names == (["Demo", "Demo CLI"] if accept else ["RawTrace QC", "XlsxPress"])
        assert load_settings().default_configuration_address == (NEW_CONFIGURATION.address if accept else None)
        assert len(calls) == 1

    @pytest.mark.parametrize("address", [DEFAULT_CONFIGURATION_ADDRESS, NEW_CONFIGURATION.address])
    def test_notice_shows_a_row_per_tool_with_a_line_per_change(
        self, fake_installed, fake_update, refreshed, address
    ) -> None:
        fake_installed()
        changed = ToolChange("Other", "other", ChangeKind.CHANGED, "Program: new")
        changes = ConfigurationChanges(
            True, (DEMO_CHANGE, changed, replace(DEMO_CHANGE, text="Release cooldown: 1 day"))
        )
        fake_update[1]["configuration"] = replace(NEW_CONFIGURATION, address=address, changes=changes)
        window = refreshed()

        window.configuration_notice.click()

        dialog = question(window)
        rows = [row.text() for row in dialog.findChildren(CardRow)]
        assert rows == [
            f"<b>Demo</b> (New tool)\n{DEMO_CHANGE.text}\nRelease cooldown: 1 day",
            "Other (Changed)\nProgram: new",
        ]
        assert (address in dialog_text(dialog)) is (address != DEFAULT_CONFIGURATION_ADDRESS)

    def test_address_saved_with_a_list_that_cannot_be_stored_survives_later_changes(
        self, fake_installed, fake_update, refreshed
    ) -> None:
        fake_installed()
        fake_update[1]["configuration"] = NEW_CONFIGURATION
        window = refreshed()
        accepted_default_configuration_path().mkdir(parents=True)

        window.configuration_notice.click()
        answer(question(window), "Accept changes")
        window.choose_placement(Placement.BOTTOM)

        assert len(message_texts(window)) == 1
        assert load_settings() == Settings(Placement.BOTTOM, NEW_CONFIGURATION.address, DEFAULT_CONFIGURATION_ADDRESS)

    def test_accepting_while_a_check_started_is_refused(
        self, qt_application, fake_installed, fake_update, refreshed
    ) -> None:
        fake_installed()
        checks, outcome = fake_update
        outcome["configuration"] = NEW_CONFIGURATION
        window = refreshed()
        window.configuration_notice.click()
        confirmation = question(window)
        release = threading.Event()
        outcome["wait"] = release
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(checks) == 2)
        assert not window.configuration_notice.isEnabled()

        answer(confirmation, "Accept changes")

        assert "busy" in dialog_text(question(window))
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert not accepted_default_configuration_path().exists()
        assert window.configuration_notice.isVisibleTo(window)

    def test_accepting_after_a_check_found_another_file_checks_again(
        self, qt_application, fake_installed, fake_update, refreshed
    ) -> None:
        fake_installed()
        checks, outcome = fake_update
        outcome["configuration"] = NEW_CONFIGURATION
        window = refreshed()
        window.configuration_notice.click()
        buttons = question(window)
        outcome["configuration"] = replace(NEW_CONFIGURATION, content=b"# another file\n" + NEW_CONFIGURATION.content)
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(checks) == 2 and window.refresh_action.isEnabled())

        answer(buttons, "Accept changes")
        wait_until(qt_application, lambda: len(checks) == 3 and window.refresh_action.isEnabled())

        assert window.configuration_notice.isVisibleTo(window)

    def test_change_without_confirmation_is_accepted_with_the_settings_changed_during_the_check(
        self, qt_application, fake_installed, fake_update, window
    ) -> None:
        fake_installed()
        checks, outcome = fake_update
        release = threading.Event()
        outcome.update(configuration=NAMES_CHANGED, wait=release)
        window.refresh()
        wait_until(qt_application, lambda: len(checks) == 1)

        window.choose_placement(Placement.BOTTOM)
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        settings = load_settings()
        assert (settings.placement, settings.default_configuration_address) == (Placement.BOTTOM, NAMES_CHANGED.address)
        assert [button.accessibleName() for button in window.application_buttons] == ["Demo", "Demo CLI"]
        assert not window.configuration_notice.isVisibleTo(window)
        assert len(checks) == 1

    def test_change_without_confirmation_that_cannot_be_stored_fails_the_check(
        self, fake_installed, fake_update, refreshed
    ) -> None:
        fake_installed()
        fake_update[1]["configuration"] = NAMES_CHANGED
        accepted_default_configuration_path().mkdir(parents=True)

        window = refreshed()
        window.menu.aboutToShow.emit()

        assert "Update check failed" in window.menu_header.text()
        assert message_texts(window) == []


OTHER_ADDRESS = "https://example.org/other.toml"
OLD_DEFAULT = "https://example.org/old/default_configuration.toml"


@pytest.fixture
def fake_download(monkeypatch: pytest.MonkeyPatch):
    """Replace the download of the page "Tool list".

    The outcome takes "result", the download or the error to return, and "wait",
    an event the download waits for. Without a result, the real download runs.
    The calls are the addresses.
    """
    calls: list[str] = []
    outcome: dict[str, object] = {}
    real_download = window_module.download_default_configuration

    def download_default_configuration(address: str) -> DownloadedConfiguration:
        calls.append(address)
        if "wait" in outcome:
            outcome["wait"].wait(5)
        if "result" not in outcome:
            return real_download(address)
        if isinstance(outcome["result"], Exception):
            raise outcome["result"]
        return outcome["result"]

    monkeypatch.setattr("perutzms_launcher.ui.window.download_default_configuration", download_default_configuration)
    return calls, outcome


def check_address(window: StripWindow, address: str) -> None:
    page = window.settings_window.tool_list
    open_page(window, page)
    page.other_button.click()
    page.address_field.setText(f" {address} ")
    page.check_button.click()


class TestDefaultConfigurationAddress:
    @pytest.mark.parametrize(
        ("download", "waiting", "accept"),
        [
            (replace(NEW_CONFIGURATION, address=OTHER_ADDRESS), False, True),
            (
                replace(NEW_CONFIGURATION, address=OTHER_ADDRESS, content=b"# other\n" + NEW_CONFIGURATION.content),
                True,
                True,
            ),
            (DownloadedConfiguration(OTHER_ADDRESS, b"", False, ConfigurationChanges(False, ())), True, False),
        ],
    )
    def test_download_from_an_address_shows_its_changes_and_accepting_applies_it(
        self, qt_application, fake_installed, fake_update, fake_download, refreshed, download, waiting, accept
    ) -> None:
        fake_installed()
        checks, update_outcome = fake_update
        if waiting:
            update_outcome["configuration"] = NEW_CONFIGURATION
        downloads, outcome = fake_download
        outcome["result"] = download
        release = threading.Event()
        outcome["wait"] = release
        window = refreshed()

        check_address(window, OTHER_ADDRESS)
        page = window.settings_window.tool_list
        assert not page.check_button.isEnabled()
        assert not window.refresh_action.isEnabled()
        release.set()
        wait_until(qt_application, window.refresh_action.isEnabled)
        dialog = question(window)
        assert OTHER_ADDRESS in dialog_text(dialog)
        assert (DEMO_CHANGE.text if download.changes.tools else "same tools") in dialog_text(dialog)
        if waiting:
            assert window.configuration_notice.isVisibleTo(window)
        answer(dialog, "Accept" if accept else "Cancel")
        wait_until(qt_application, window.refresh_action.isEnabled)
        assert page.other_button.isChecked() is accept
        assert page.address_field.text() == (OTHER_ADDRESS if accept else "")
        update_outcome.update(configuration=None, configuration_failed=True)
        window._check_timer.timeout.emit()
        wait_until(qt_application, lambda: len(checks) == 2 and window.refresh_action.isEnabled())

        assert downloads == [OTHER_ADDRESS]
        assert len(checks) == 2
        assert load_settings().default_configuration_address == (OTHER_ADDRESS if accept else None)
        assert accepted_default_configuration_path().is_file() is accept
        assert window.configuration_notice.isVisibleTo(window) is (waiting and not accept)

    @pytest.mark.parametrize(
        ("address", "error"),
        [
            ("http://example.org/other.toml", None),
            (OTHER_ADDRESS, DefaultConfigurationError("No connection.")),
        ],
    )
    def test_refused_address_or_failed_download_shows_the_problem_and_changes_nothing(
        self, qt_application, fake_installed, fake_download, refreshed, address, error
    ) -> None:
        fake_installed()
        downloads, outcome = fake_download
        if error is not None:
            outcome["result"] = error
        window = refreshed()
        page = window.settings_window.tool_list

        check_address(window, address)
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert page.problem_label.text() == str(error or find_address_problem(address))
        assert message_texts(window) == []
        assert page.address_field.text().strip() == address
        page.address_field.setText(OTHER_ADDRESS)
        assert not page.problem_label.isVisible()
        assert downloads == [address]
        assert load_settings() == Settings()
        assert not accepted_default_configuration_path().exists()

    def test_failed_download_shows_a_message_when_the_window_was_closed(
        self, qt_application, fake_installed, fake_download, refreshed
    ) -> None:
        fake_installed()
        _, outcome = fake_download
        outcome["result"] = DefaultConfigurationError("No connection.")
        outcome["wait"] = threading.Event()
        window = refreshed()

        check_address(window, OTHER_ADDRESS)
        window.settings_window.close()
        outcome["wait"].set()
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert "No connection." in dialog_text(question(window))

    @pytest.mark.parametrize(("button", "expected"), [("Accept", DEFAULT_CONFIGURATION_ADDRESS), ("Cancel", None)])
    def test_choosing_the_facility_list_downloads_it_and_asks(
        self, qt_application, fake_installed, fake_download, refreshed, button, expected
    ) -> None:
        fake_installed()
        downloads, outcome = fake_download
        outcome["result"] = replace(NEW_CONFIGURATION, address=DEFAULT_CONFIGURATION_ADDRESS)
        window = refreshed()
        window._settings = Settings(default_configuration_address=OTHER_ADDRESS)
        page = window.settings_window.tool_list
        open_page(window, page)
        assert page.other_button.isChecked()

        page.facility_button.click()
        wait_until(qt_application, window.refresh_action.isEnabled)
        answer(question(window), button)
        wait_until(qt_application, window.refresh_action.isEnabled)

        assert downloads == [DEFAULT_CONFIGURATION_ADDRESS]
        assert load_settings().default_configuration_address == expected
        assert page.facility_button.isChecked() is (button == "Accept")

    def test_problem_with_an_address_has_a_button_for_it(self, window, opened_urls) -> None:
        page = window.settings_window.tool_list
        page.show_problem(TRY_AGAIN)

        next(b for b in page.findChildren(QtWidgets.QPushButton) if b.text() == "Report a problem").click()

        assert opened_urls == [REPORT_URL]


class TestShippedAddress:
    @pytest.mark.parametrize(
        ("address", "button", "expected"),
        [
            (OLD_DEFAULT, None, DEFAULT_CONFIGURATION_ADDRESS),
            (OTHER_ADDRESS, "Switch", DEFAULT_CONFIGURATION_ADDRESS),
            (OTHER_ADDRESS, "Cancel", OTHER_ADDRESS),
            (OTHER_ADDRESS, "close", OTHER_ADDRESS),
        ],
    )
    def test_follows_the_old_default_and_asks_before_the_first_check_for_an_own_address(
        self, qt_application, fake_installed, fake_update, address, button, expected
    ) -> None:
        fake_installed()
        checks, outcome = fake_update
        window = StripWindow(Settings(Placement.LEFT, address, OLD_DEFAULT))

        window.check_shipped_address()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)
        if button is not None:
            assert checks == []
            box = question(window)
            assert OTHER_ADDRESS in dialog_text(box)
            assert DEFAULT_CONFIGURATION_ADDRESS in dialog_text(box)
            if button == "close":
                box.close()
            else:
                answer(box, button)
        wait_until(qt_application, lambda: len(checks) == 1 and window.refresh_action.isEnabled())

        assert outcome["address"] == expected
        assert load_settings() == Settings(Placement.LEFT, expected, DEFAULT_CONFIGURATION_ADDRESS)
        shiboken6.delete(window)


class TestMessages:
    @pytest.mark.parametrize("kind", ["message", "ask", "list"])
    def test_dialogs_open_centred_on_the_strips_screen(
        self, qt_application, monkeypatch: pytest.MonkeyPatch, kind: str
    ) -> None:
        second = FakeScreen(QtCore.QRect(1920, 100, 1280, 720), name="Second")
        window = StripWindow(Settings(placement=Placement.BOTTOM))
        monkeypatch.setattr(StripWindow, "screen", lambda _self: second)
        window._place_on(second, force=True)

        if kind == "message":
            show_message(window, "Title", "Short", "A long informative text. " * 20)
        elif kind == "ask":
            ask(
                window,
                "Title",
                "Question?",
                details="Long details. " * 20,
                accept_text="Accept",
                on_accept=lambda: None,
            )
        else:
            ask_about_changes(
                window,
                "Title",
                "Question?",
                details="Details",
                changes=(DEMO_CHANGE,),
                note="",
                accept_text="Accept",
                on_accept=lambda: None,
            )
        dialog = question(window)
        qt_application.processEvents()

        area = second.availableGeometry()
        assert abs(dialog.geometry().center().x() - area.center().x()) <= 30
        assert abs(dialog.geometry().center().y() - area.center().y()) <= 30
        dialog.close()
        shiboken6.delete(window)

    def test_copy_gives_the_whole_message_which_is_plain_text(self, qt_application, window) -> None:
        text = "<b>Text</b>"
        items = [f"Item {number}" for number in range(30)]
        dialog = show_message(window, "Title", "<b>Heading</b>", text, items=items)

        QtTest.QTest.keySequence(dialog.focusWidget(), QtGui.QKeySequence.StandardKey.Copy)

        assert qt_application.clipboard().text() == "\n\n".join(["<b>Heading</b>", text, *items])
        labels = dialog.findChildren(QtWidgets.QLabel)
        formats = {label.text(): label.textFormat() for label in labels}
        assert formats["<b>Heading</b>"] == formats[text] == QtCore.Qt.TextFormat.PlainText

    def test_dialog_without_a_picture_of_its_own_shows_the_launchers_icon(self, window) -> None:
        dialog = show_message(window, "Title", "Heading", "Text", None)

        pictures = [label.pixmap().toImage() for label in dialog.findChildren(QtWidgets.QLabel) if not label.text()]
        assert pictures == [image(launcher_icon())]

    def test_screen_reader_gets_the_message_as_description_of_the_dialog(self, window) -> None:
        dialog = show_message(window, "Title", "Heading", "Text")

        interface = QtGui.QAccessible.queryAccessibleInterface(dialog)
        assert interface.role() == QtGui.QAccessible.Role.Dialog
        assert interface.text(QtGui.QAccessible.Text.Description) == "Heading\nText"

    def test_long_dialog_fits_on_a_small_screen(self, window, monkeypatch: pytest.MonkeyPatch) -> None:
        small = FakeScreen(QtCore.QRect(0, 0, 1000, 420))
        monkeypatch.setattr(StripWindow, "screen", lambda _self: small)

        dialog = show_message(window, "Title", "Heading", "Text. " * 200, items=["Item"] * 30)

        assert small.availableGeometry().contains(dialog.geometry())

    def test_many_changes_of_the_tool_list_scroll(self, window) -> None:
        changes = [replace(DEMO_CHANGE, package=str(number)) for number in range(40)]

        ask_about_changes(
            window, "Title", "Question?", details="", changes=changes, note="", accept_text="OK", on_accept=lambda: None
        )

        dialog = question(window)
        [area] = dialog.findChildren(QtWidgets.QScrollArea)
        assert area.widget().height() > area.height()
        assert window.screen().availableGeometry().contains(dialog.geometry())

    def test_repeated_unexpected_error_opens_no_second_message(self, window) -> None:
        for _ in range(2):
            report_unexpected_error(window, RuntimeError("bug"))

        assert len(message_texts(window)) == 1

    @pytest.mark.parametrize(
        ("text", "items", "button", "url"),
        [
            (TRY_AGAIN, (), "Report a problem", REPORT_URL),
            ("", (f"First. {TRY_AGAIN}", f"Second. {TRY_AGAIN}"), "Report a problem", REPORT_URL),
            (f"Report it at {ISSUES_URL} and attach", (), "Report a problem", REPORT_URL),
            (f"described at {PRIVATE_REPOSITORIES_URL}, then", (), "Open instructions", PRIVATE_REPOSITORIES_URL),
            (f"Install Git from {DOWNLOAD_URL}, then", (), "Get Git", DOWNLOAD_URL),
            (f"Install uv as described at {INSTALL_URL}, then", (), "Get uv", INSTALL_URL),
        ],
        ids=["text", "items", "issues", "private-repositories", "git", "uv"],
    )
    def test_show_message_has_a_button_for_an_address(self, window, opened_urls, text, items, button, url) -> None:
        box = show_message(window, "Title", "Heading", text, items=items)

        assert set(dialog_buttons(box)) == {"OK", button}
        answer(box, button)
        assert opened_urls == [url]

    @pytest.mark.parametrize(
        "close",
        [QtWidgets.QDialog.close, lambda box: QtTest.QTest.keyClick(box, QtCore.Qt.Key.Key_Escape)],
        ids=["window-x", "escape"],
    )
    def test_message_with_several_buttons_can_be_closed(self, window, close) -> None:
        box = show_message(window, "Title", "Heading", TRY_AGAIN, action=("Show log", lambda: None))

        close(box)

        assert not (shiboken6.isValid(box) and box.isVisible())

    def test_message_about_a_page_that_cannot_be_opened_does_not_offer_it_again(self, window, monkeypatch) -> None:
        monkeypatch.setattr(QtGui.QDesktopServices, "openUrl", lambda _: False)

        open_web_page(window, QtCore.QUrl(REPORT_URL))

        [box] = window.findChildren(QtWidgets.QDialog)
        assert REPORT_URL in dialog_text(box)
        assert list(dialog_buttons(box)) == ["OK"]


class TestSecondStart:
    @pytest.mark.parametrize("found", [True, False])
    def test_second_start_activates_strip_or_shows_message(
        self, qt_application, monkeypatch: pytest.MonkeyPatch, found: bool
    ) -> None:
        activated: list[str] = []
        messages: list[str] = []
        monkeypatch.setattr(app_module, "lock_instance", lambda: None)
        monkeypatch.setattr(app_module, "activate_window", lambda title: activated.append(title) or found)
        monkeypatch.setattr(app_module, "QApplication", lambda _argv: qt_application)
        monkeypatch.setattr(app_module.MessageDialog, "run", lambda dialog: messages.append(dialog_text(dialog)))

        assert app_module.main() == 0
        assert activated == [TITLE]
        assert [("already running" in message) for message in messages] == ([] if found else [True])


class TestUvProblem:
    @pytest.fixture
    def start(self, qt_application, monkeypatch: pytest.MonkeyPatch):
        """Start the launcher with an old uv, updated after the first check, and click buttons in the dialog.

        Returns the exit code, the texts of the dialog and the messages shown by the strip.
        """

        def start_and_click(*buttons: str) -> tuple[int, list[str], list[str]]:
            texts: list[str] = []
            messages: list[str] = []
            problems = [UvProblem(message="uv is too old", advice="Update it", command="update uv"), None]

            def click() -> None:
                dialog = qt_application.activeModalWidget()
                assert dialog.windowTitle() == TITLE
                texts.extend(label.text() for label in dialog.findChildren(QtWidgets.QLabel))
                for text in buttons:
                    assert dialog.isVisible()
                    answer(dialog, text)

            monkeypatch.setattr(sys, "excepthook", sys.excepthook)
            monkeypatch.setattr(app_module, "lock_instance", object)
            monkeypatch.setattr(app_module, "QApplication", lambda _argv: qt_application)
            monkeypatch.setattr(
                qt_application, "arguments", lambda: ["perutzms-launcher", "--updated-from", "0.0.1"], raising=False
            )
            monkeypatch.setattr(qt_application, "exec", lambda: 7)
            monkeypatch.setattr(app_module, "find_uv_problem", lambda: problems.pop(0))
            monkeypatch.setattr(
                app_module, "show_message", lambda _parent, _title, _heading, text, _picture=None: messages.append(text)
            )
            monkeypatch.setattr(StripWindow, "refresh", lambda _self: None)
            QtCore.QTimer.singleShot(0, click)
            return app_module.main(), texts, messages

        return start_and_click

    def test_opens_the_strip_after_uv_was_updated(self, qt_application, start) -> None:
        code, texts, messages = start("Copy command", "Check again")

        assert code == 7
        assert qt_application.clipboard().text() == "update uv"
        (updated,) = messages
        assert "was updated" in updated
        assert [text for text in texts if text in (updated, "uv is too old", "Update it")] == [
            updated,
            "uv is too old",
            "Update it",
        ]

    def test_quits_without_opening_the_strip(self, start, monkeypatch: pytest.MonkeyPatch) -> None:
        opened: list[object] = []
        monkeypatch.setattr(app_module, "StripWindow", opened.append)

        code, _, messages = start("Quit")

        assert (code, opened, messages) == (0, [], [])


class TestFirstStart:
    @pytest.fixture
    def start(self, qt_application, monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
        """Start the launcher with command line arguments and return the messages it shows."""
        messages: list[str] = []

        def show_message(parent, _title, _heading, text, _picture=None, **_options) -> QtWidgets.QDialog:
            messages.append(text)
            return QtWidgets.QDialog(parent)

        def start(*arguments: str) -> list[str]:
            messages.clear()
            monkeypatch.setattr(qt_application, "arguments", lambda: ["perutzms-launcher", *arguments], raising=False)
            assert app_module.main() == 0
            return list(messages)

        monkeypatch.setattr(sys, "excepthook", sys.excepthook)
        monkeypatch.setattr(app_module, "lock_instance", object)
        monkeypatch.setattr(app_module, "QApplication", lambda _argv: qt_application)
        monkeypatch.setattr(qt_application, "exec", lambda: 0)
        monkeypatch.setattr(app_module, "find_uv_problem", lambda: None)
        monkeypatch.setattr(app_module, "show_message", show_message)
        monkeypatch.setattr(window_module, "show_message", show_message)
        monkeypatch.setattr(StripWindow, "refresh", lambda _self: None)
        return start

    def test_sets_the_icon_and_explains_the_strip_only_once(self, qt_application, start) -> None:
        qt_application.setWindowIcon(QtGui.QIcon())
        (message,) = start()

        assert not qt_application.windowIcon().isNull()
        assert "In the settings" in message
        assert start() == []

    @pytest.mark.parametrize("content", ['placement = "bottom"\n', "placement = \n"], ids=["valid", "unreadable"])
    def test_existing_settings_file_is_no_first_start_and_stays(
        self, start, user_config_directory: Path, content: str
    ) -> None:
        user_config_directory.mkdir()
        path = user_config_directory / "settings.toml"
        path.write_text(content, encoding="utf-8")

        assert start() == []
        assert path.read_text(encoding="utf-8") == content

    def test_waits_for_the_next_start_after_a_self_update(self, start) -> None:
        (message,) = start("--updated-from", "0.0.1")
        (hint,) = start()

        assert "was updated" in message
        assert "In the settings" in hint


class TestStartupErrors:
    @pytest.fixture(autouse=True)
    def usable_uv(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(app_module, "find_uv_problem", lambda: None)

    @pytest.mark.parametrize("log_fails", [False, True], ids=["with-log", "without-log"])
    def test_shows_message_box_and_reports_failure_when_startup_fails(
        self, qt_application, monkeypatch: pytest.MonkeyPatch, message_box, user_log_directory, caplog, log_fails: bool
    ) -> None:
        if log_fails:

            def raise_os_error() -> Path:
                raise OSError("denied")

            monkeypatch.setattr(app_module, "configure_logging", raise_os_error)
        monkeypatch.setattr(app_module, "lock_instance", object)
        monkeypatch.setattr(app_module, "QApplication", lambda _argv: qt_application)
        monkeypatch.setattr(app_module, "load_settings", lambda: (_ for _ in ()).throw(RuntimeError("boom")))

        with caplog.at_level(logging.ERROR):
            assert app_module.main() == STARTUP_FAILED_EXIT_CODE

        assert "failed to start" in caplog.text
        assert len(message_box) == 1
        title, message, error = message_box[0]
        assert title == TITLE
        assert error is True
        assert str(user_log_directory) in message
        assert "close it before" in message
        assert "uv tool install --managed-python --force perutzms-launcher" in message
        if log_fails:
            assert "could not be opened" in message
            assert "RuntimeError: boom" in message

    def test_starts_without_log_file_and_warns_user(
        self, qt_application, monkeypatch: pytest.MonkeyPatch, message_box, user_log_directory, fake_installed
    ) -> None:
        shown: list[str] = []

        def raise_os_error() -> Path:
            raise OSError("denied")

        monkeypatch.setattr(sys, "excepthook", sys.excepthook)
        monkeypatch.setattr(app_module, "configure_logging", raise_os_error)
        monkeypatch.setattr(app_module, "is_first_start", lambda: False)
        monkeypatch.setattr(app_module, "lock_instance", object)
        monkeypatch.setattr(app_module, "QApplication", lambda _argv: qt_application)
        monkeypatch.setattr(qt_application, "exec", lambda: 0)
        monkeypatch.setattr(
            app_module,
            "show_message",
            lambda _parent, _title, _heading, text: shown.append(text),
        )
        fake_installed()

        assert app_module.main() == 0
        assert message_box == []
        assert len(shown) == 1
        assert str(user_log_directory) in shown[0]
