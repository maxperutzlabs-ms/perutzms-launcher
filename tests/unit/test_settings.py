"""Unit tests for the launcher's settings file."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from perutzms_launcher.settings import Placement, Settings, load_settings, save_settings


@pytest.fixture
def settings_file(user_config_directory: Path) -> Path:
    return user_config_directory / "settings.toml"


class TestLoadSettings:
    def test_missing_file_gives_defaults(self, settings_file: Path) -> None:
        assert load_settings() == Settings(placement=Placement.LEFT)
        assert not settings_file.exists()

    @pytest.mark.parametrize(
        "content",
        [
            b"placement = \n",
            b'placement = "top"\n',
            b"placement = 3\n",
            b'placement = "\xff"\n',
            b'default_configuration_address = "http://example.org/default_configuration.toml"\n',
        ],
        ids=["invalid-toml", "unknown-placement", "wrong-type", "not-utf-8", "refused-address"],
    )
    def test_unreadable_file_or_invalid_value_gives_defaults_and_is_logged(
        self, settings_file: Path, content: bytes, caplog: pytest.LogCaptureFixture
    ) -> None:
        settings_file.parent.mkdir(parents=True)
        settings_file.write_bytes(content)

        with caplog.at_level(logging.WARNING, logger="perutzms_launcher"):
            settings = load_settings()

        assert settings == Settings()
        assert [record.levelno for record in caplog.records] == [logging.WARNING]


class TestSaveSettings:
    def test_creates_the_folder_and_round_trips(self, settings_file: Path) -> None:
        settings = Settings(placement=Placement.BOTTOM, default_configuration_address="https://example.org/tools.toml")

        save_settings(settings)

        assert settings_file.is_file()
        assert load_settings() == settings

    def test_drops_unknown_keys(self, settings_file: Path) -> None:
        settings_file.parent.mkdir(parents=True)
        settings_file.write_text('other = 1\nplacement = "window"\n', encoding="utf-8")

        save_settings(load_settings())

        assert settings_file.read_text(encoding="utf-8") == 'placement = "window"\n'

    def test_file_that_cannot_be_written_is_logged(self, settings_file: Path, caplog: pytest.LogCaptureFixture) -> None:
        settings_file.mkdir(parents=True)

        with caplog.at_level(logging.WARNING, logger="perutzms_launcher"):
            save_settings(Settings(placement=Placement.BOTTOM))

        assert [record.levelno for record in caplog.records] == [logging.WARNING]
