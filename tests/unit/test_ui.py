"""Unit tests for the strip window, with fake installed tools."""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from collections.abc import Callable, Iterator
from itertools import combinations
from pathlib import Path

import pytest
from perutzms_launcher.errors import TRY_AGAIN, LaunchError, UvNotFoundError
from perutzms_launcher.installed import InstalledTool, InstalledTools
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.settings import Placement, Settings, load_settings

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shiboken6
from perutzms_launcher.ui.icons import ICON_SIZE, application_icon
from perutzms_launcher.ui.messages import install_excepthook
from perutzms_launcher.ui.window import StripWindow
from perutzms_launcher.ui.worker import run_in_background
from PySide6 import QtCore, QtGui, QtWidgets

UV_PROBLEM = UvNotFoundError("uv is missing")


def tool(name: str, extras: tuple[str, ...] = ()) -> InstalledTool:
    return InstalledTool(
        name=name,
        version="1.0",
        requirement=None,
        extras=extras,
        directory=Path("tools") / name,
        executables={},
    )


def image(icon) -> object:
    return icon.pixmap(ICON_SIZE, ICON_SIZE).toImage()


def wait_until(application, condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "Timed out waiting for the UI."
        application.processEvents()
        time.sleep(0.005)
    application.processEvents()


@pytest.fixture(scope="module")
def qt_application():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


@pytest.fixture
def fake_installed(monkeypatch: pytest.MonkeyPatch):
    def install(*tools: InstalledTool, error: Exception | None = None) -> None:
        def read_installed_tools() -> InstalledTools:
            if error is not None:
                raise error
            return InstalledTools(tools={t.name: t for t in tools}, broken=())

        monkeypatch.setattr("perutzms_launcher.strip.read_installed_tools", read_installed_tools)

    return install


@pytest.fixture
def window(qt_application) -> Iterator[StripWindow]:
    window = StripWindow()
    yield window
    for box in window.findChildren(QtWidgets.QMessageBox):
        box.close()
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
    return [box.text() for box in window.findChildren(QtWidgets.QMessageBox)]


class FakeProcess:
    def __init__(self) -> None:
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode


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

    def launch(application, tool):
        calls.append(application.name)
        if "wait" in outcome:
            outcome["wait"].wait(5)
        if "error" in outcome:
            raise outcome["error"]
        return outcome.get("process") or FakeProcess()

    monkeypatch.setattr("perutzms_launcher.ui.window.launch", launch)
    return calls, outcome


def menu_action(button: QtWidgets.QToolButton, text: str) -> QtGui.QAction:
    return next(action for action in button.actions() if action.text() == text)


class TestStripWindow:
    @pytest.mark.parametrize(
        ("tools", "error", "rawtrace_state", "xlsxpress_state"),
        [
            ((tool("rawtrace-qc", ("gui",)), tool("xlsxpress")), None, PackageState.INSTALLED, PackageState.INSTALLED),
            ((tool("rawtrace-qc"),), None, PackageState.INSTALLATION_CHANGE, PackageState.NOT_INSTALLED),
            ((), UV_PROBLEM, None, None),
        ],
    )
    def test_shows_one_icon_per_application_with_its_state(
        self, fake_installed, refreshed, tools, error, rawtrace_state, xlsxpress_state
    ) -> None:
        fake_installed(*tools, error=error)

        window = refreshed()

        expected = [("RawTrace QC", rawtrace_state), ("XlsxPress", xlsxpress_state)]
        buttons = window.application_buttons
        assert [button.toolTip().splitlines()[0] for button in buttons] == ["RawTrace QC", "XlsxPress"]
        for button, (name, state) in zip(buttons, expected, strict=True):
            assert image(button.icon()) == image(application_icon(name, state))
        assert ("unknown" in buttons[0].toolTip().splitlines()[-1].lower()) is (error is not None)
        assert window.uv_notice.isVisibleTo(window) is (error is not None)

    def test_each_state_has_its_own_icon(self, qt_application) -> None:
        states = [None, *PackageState]

        images = [image(application_icon("Demo", state)) for state in states]

        assert all(a != b for a, b in combinations(images, 2))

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
        ],
    )
    def test_placement_chosen_in_the_menu_is_applied_and_saved(
        self, qt_application, fake_installed, placement, direction, frameless
    ) -> None:
        fake_installed()
        start = Placement.WINDOW if placement == Placement.LEFT else Placement.LEFT
        window = StripWindow(Settings(placement=start))
        window.show()
        window.refresh()
        wait_until(qt_application, window.refresh_action.isEnabled)

        window.placement_actions[placement].trigger()
        qt_application.processEvents()

        area = QtGui.QGuiApplication.primaryScreen().availableGeometry()
        assert load_settings().placement == placement
        assert window.isVisible()
        assert window.layout().direction() == direction
        assert bool(window.windowFlags() & QtCore.Qt.WindowType.FramelessWindowHint) is frameless
        if placement == Placement.LEFT:
            assert window.x() == area.left()
            assert window.y() == area.top() + (area.height() - window.height()) // 2
        elif placement == Placement.BOTTOM:
            assert window.x() == area.left() + (area.width() - window.width()) // 2
            assert window.y() + window.height() == area.top() + area.height()
        shiboken6.delete(window)

    def test_strip_moves_back_into_place_when_the_screen_changes(self, qt_application, window) -> None:
        window.show()
        screen = QtGui.QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        window.setGeometry(area.left() + 100, area.top() + 10, window.width(), window.height())

        screen.availableGeometryChanged.emit(area)

        assert window.x() == area.left()
        assert window.y() == area.top() + (area.height() - window.height()) // 2


class TestApplicationActions:
    @pytest.mark.parametrize(
        ("tools", "error", "index", "launched", "information"),
        [
            ((tool("rawtrace-qc", ("gui",)),), None, 0, ["RawTrace QC"], None),
            ((tool("xlsxpress"),), None, 1, [], "install-only"),
            ((), UV_PROBLEM, 0, [], "Unknown"),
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
        wait_until(qt_application, button.isEnabled)

        assert calls == launched
        texts = message_texts(window)
        assert len(texts) == (information is not None)
        if information is not None:
            assert information in texts[0]

    def test_second_click_is_ignored_while_starting_and_finished_processes_are_dropped(
        self, qt_application, fake_installed, fake_launch, refreshed
    ) -> None:
        fake_installed(tool("rawtrace-qc", ("gui",)))
        calls, outcome = fake_launch
        window = refreshed()
        button = window.application_buttons[0]
        finished, running = FakeProcess(), FakeProcess()
        outcome["process"] = finished
        button.click()
        wait_until(qt_application, button.isEnabled)
        finished.returncode = 0
        release = threading.Event()
        outcome.update(process=running, wait=release)

        button.click()
        button.click()
        assert not button.isEnabled()
        release.set()
        wait_until(qt_application, button.isEnabled)

        assert len(calls) == 2
        assert window.processes == [running]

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
        wait_until(qt_application, button.isEnabled)

        [box] = window.findChildren(QtWidgets.QMessageBox)
        assert box.text() == "RawTrace QC stopped."
        buttons = [b for b in box.buttons() if b.text() == "Show output"]
        assert len(buttons) == (output_path is not None)
        if buttons:
            buttons[0].click()
            assert [Path(url) for url in opened_urls] == [output_path]

    def test_documentation_opens_in_the_browser(self, fake_installed, opened_urls, refreshed) -> None:
        fake_installed()
        window = refreshed()

        menu_action(window.application_buttons[0], "Documentation").trigger()

        assert opened_urls == ["https://github.com/maxperutzlabs-ms/rawtrace-qc"]

    @pytest.mark.parametrize(("text", "is_file"), [("Show log", True), ("Open log folder", False)])
    def test_strip_menu_opens_the_log(self, window, opened_urls, user_log_directory, text, is_file) -> None:
        next(action for action in window.menu.actions() if action.text() == text).trigger()

        expected = user_log_directory / "perutzms-launcher.log" if is_file else user_log_directory
        assert [Path(url) for url in opened_urls] == [expected]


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
