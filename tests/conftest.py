"""Shared fixtures for all tests."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def user_config_directory(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config_directory = tmp_path / "config"
    monkeypatch.setattr("perutzms_launcher.system.user_config_directory", lambda: config_directory)
    return config_directory
