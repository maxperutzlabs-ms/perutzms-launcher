"""Shared fixtures for all tests."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path

import pytest

_TESTS_ROOT = Path(__file__).resolve().parent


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
