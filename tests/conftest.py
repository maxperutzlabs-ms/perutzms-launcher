"""Shared fixtures for all tests."""

from __future__ import annotations

import logging
import sys
import urllib.error
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Self

import pytest
from perutzms_launcher.configuration import DownloadedConfiguration
from perutzms_launcher.definitions import Level, load_definition_file
from perutzms_launcher.merge import ConfigurationChanges

_TESTS_ROOT = Path(__file__).resolve().parent
TEST_RUN_KEY = r"Software\perutzms-launcher-tests\Run"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        for tier in ("unit", "integration"):
            if item.path.is_relative_to(_TESTS_ROOT / tier):
                item.add_marker(getattr(pytest.mark, tier))


@pytest.fixture(scope="session", autouse=True)
def isolated_uv_tool_directories(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """Point uv's tool folders at temporary folders for the whole test session.

    Set before any test runs, so that no test, including one that forgets a fixture, can install, change or remove
    the developer's own uv tools.
    """
    tool_root = tmp_path_factory.mktemp("uv-tools")
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("UV_TOOL_DIR", str(tool_root / "tools"))
        monkeypatch.setenv("UV_TOOL_BIN_DIR", str(tool_root / "bin"))
        yield tool_root


@pytest.fixture(autouse=True)
def user_config_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config_directory = tmp_path / "config"
    monkeypatch.setattr("perutzms_launcher.system.user_config_directory", lambda: config_directory)
    return config_directory


@pytest.fixture(autouse=True)
def user_log_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    log_directory = tmp_path / "logs"
    monkeypatch.setattr("perutzms_launcher.system.user_log_directory", lambda: log_directory)
    logger = logging.getLogger("perutzms_launcher")
    handlers, level = list(logger.handlers), logger.level
    yield log_directory
    for handler in set(logger.handlers) - set(handlers):
        logger.removeHandler(handler)
        handler.close()
    logger.setLevel(level)


@pytest.fixture(autouse=True)
def shipped_default_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    """Use a fixed copy in place of the shipped default configuration, so that tests do not depend on its tools.

    Autouse, so that the facility can change the shipped file without breaking tests.
    """
    path = _TESTS_ROOT / "data" / "default_configuration.toml"
    monkeypatch.setattr(
        "perutzms_launcher.configuration.load_shipped_default_configuration",
        lambda: load_definition_file(path, Level.DEFAULT),
    )


@pytest.fixture(autouse=True)
def default_configuration_download(monkeypatch: pytest.MonkeyPatch) -> dict[str, DownloadedConfiguration | Exception]:
    """Replace the download in the check for updates; by default it finds the default configuration in use.

    Autouse, so that no test that runs the real check downloads from the internet. Set the key "outcome" to the
    download or the error to return.
    """
    outcome: dict[str, DownloadedConfiguration | Exception] = {}

    def download_default_configuration(address: str) -> DownloadedConfiguration:
        result = outcome.get("outcome", DownloadedConfiguration(address, b"", False, ConfigurationChanges(False, ())))
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("perutzms_launcher.updates.download_default_configuration", download_default_configuration)
    return outcome


class FakeResponse:
    def __init__(self, content: bytes, url: str) -> None:
        self.content = content
        self.url = url

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int) -> bytes:
        return self.content[:size]


@pytest.fixture(autouse=True)
def serve(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    """Replace downloads from the web; by default they fail as they do without network.

    Autouse, so that only tests marked `network` download from the internet. Call it with the content to serve or the error to raise,
    and optionally the address that the download ends at. It returns the list of requested addresses.
    """

    def serve(content: bytes | Exception, final_url: str | None = None) -> list[str]:
        requested: list[str] = []

        def urlopen(address: str, timeout: float) -> FakeResponse:
            requested.append(address)
            if isinstance(content, Exception):
                raise content
            return FakeResponse(content, final_url or address)

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        return requested

    if request.node.get_closest_marker("network") is None:
        serve(urllib.error.URLError("no network in tests"))
    return serve


@pytest.fixture(autouse=True)
def autostart_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    """Point the autostart registry key at a test key under `HKCU\\Software`, and remove it after the test.

    Autouse, so that no test can write the real key that Windows starts programs from at sign-in.
    """
    monkeypatch.setattr("perutzms_launcher.system.RUN_KEY", TEST_RUN_KEY)
    yield TEST_RUN_KEY
    if sys.platform == "win32":
        import winreg

        for key in (TEST_RUN_KEY, TEST_RUN_KEY.rpartition("\\")[0]):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
            except FileNotFoundError:
                pass


@pytest.fixture(autouse=True)
def message_box(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, bool]]:
    """Record calls to `system.show_message_box()` instead of opening a Windows message box.

    Autouse, so that no test can block on a modal dialog. Call it as
    `system.show_message_box()` so that this fixture replaces it.
    """
    calls: list[tuple[str, str, bool]] = []

    def show_message_box(title: str, message: str, *, error: bool = False) -> None:
        calls.append((title, message, error))

    monkeypatch.setattr("perutzms_launcher.system.show_message_box", show_message_box)
    return calls
