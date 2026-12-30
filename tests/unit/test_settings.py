"""Unit tests for the launcher's settings file."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from perutzms_launcher.errors import SettingsError
from perutzms_launcher.settings import (
    DEFAULT_CONFIGURATION_ADDRESS,
    Behaviour,
    IconSize,
    Placement,
    Settings,
    follow_shipped_address,
    load_settings,
    save_settings,
)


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
            b"shipped_configuration_address = 3\n",
            b"screen = 3\n",
            b'screen = ""\n',
            b'behaviour = "floating"\n',
            b"behaviour = 3\n",
            b"cooldown = -1\n",
            b"cooldown = 100\n",
            b"cooldown = true\n",
            b"package_cooldowns = 3\n",
            b'package_cooldowns = {"no name" = 3}\n',
            b"package_cooldowns = {xlsxpress = 1.5}\n",
            b"postponed_update = 3\n",
            b'icon_size = "huge"\n',
        ],
        ids=[
            "invalid-toml",
            "unknown-placement",
            "wrong-type",
            "not-utf-8",
            "refused-address",
            "wrong-shipped-address",
            "wrong-screen-type",
            "empty-screen",
            "unknown-behaviour",
            "wrong-behaviour-type",
            "negative-cooldown",
            "too-long-cooldown",
            "wrong-cooldown-type",
            "wrong-package-cooldowns-type",
            "invalid-package-name",
            "wrong-package-cooldown-type",
            "wrong-postponed-update-type",
            "unknown-icon-size",
        ],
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

    def test_invalid_package_cooldown_keeps_the_others(self, settings_file: Path) -> None:
        settings_file.parent.mkdir(parents=True)
        settings_file.write_text("[package_cooldowns]\nxlsxpress = 100\nRawTrace_QC = 99\n", encoding="utf-8")

        assert load_settings().package_cooldowns == {"rawtrace-qc": 99}


class TestSaveSettings:
    @pytest.mark.parametrize("behaviour", [Behaviour.ON_TOP, Behaviour.AUTO_HIDE])
    def test_creates_the_folder_and_round_trips(self, settings_file: Path, behaviour: Behaviour) -> None:
        settings = Settings(
            Placement.BOTTOM,
            "https://example.org/tools.toml",
            DEFAULT_CONFIGURATION_ADDRESS,
            "LF27T450F:SN000001",
            behaviour,
            postponed_update="2.0",
            icon_size=IconSize.LARGE,
        )

        save_settings(settings)

        assert settings_file.is_file()
        assert load_settings() == settings

    @pytest.mark.parametrize("cooldown", [None, 0, 3])
    def test_cooldowns_round_trip(self, settings_file: Path, cooldown: int | None) -> None:
        settings = Settings(cooldown=cooldown, package_cooldowns={"xlsxpress": 0, "profasta": 2})

        save_settings(settings)

        assert load_settings() == settings

    def test_drops_unknown_keys(self, settings_file: Path) -> None:
        settings_file.parent.mkdir(parents=True)
        settings_file.write_text('other = 1\nplacement = "window"\n', encoding="utf-8")

        save_settings(load_settings())

        saved = settings_file.read_text(encoding="utf-8")
        assert saved == 'placement = "window"\nbehaviour = "normal"\nicon_size = "medium"\n'

    def test_failed_write_raises_is_logged_and_keeps_the_old_file(
        self, settings_file: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
    ) -> None:
        def replace(self: Path, target: Path) -> Path:
            raise PermissionError("write-protected")

        old = Settings(placement=Placement.BOTTOM)
        save_settings(old)
        monkeypatch.setattr(Path, "replace", replace)

        with caplog.at_level(logging.WARNING, logger="perutzms_launcher"), pytest.raises(SettingsError):
            save_settings(Settings(placement=Placement.WINDOW))

        assert [record.levelno for record in caplog.records] == [logging.WARNING]
        assert load_settings() == old
        assert list(settings_file.parent.iterdir()) == [settings_file]


OLD_DEFAULT = "https://example.org/old/default_configuration.toml"
OWN = "https://example.org/own.toml"


class TestFollowShippedAddress:
    @pytest.mark.parametrize(
        ("address", "shipped", "expected", "ask"),
        [
            (None, None, Settings(), False),
            (OWN, None, Settings(default_configuration_address=OWN), False),
            (
                OLD_DEFAULT,
                OLD_DEFAULT,
                Settings(Placement.LEFT, DEFAULT_CONFIGURATION_ADDRESS, DEFAULT_CONFIGURATION_ADDRESS),
                False,
            ),
            (
                DEFAULT_CONFIGURATION_ADDRESS,
                OLD_DEFAULT,
                Settings(Placement.LEFT, DEFAULT_CONFIGURATION_ADDRESS, DEFAULT_CONFIGURATION_ADDRESS),
                False,
            ),
            (OWN, OLD_DEFAULT, Settings(Placement.LEFT, OWN, DEFAULT_CONFIGURATION_ADDRESS), True),
        ],
        ids=["no-address", "no-shipped-address", "old-default", "new-default", "own-address"],
    )
    def test_switches_from_the_old_default_and_asks_once_for_an_own_address(
        self, address: str | None, shipped: str | None, expected: Settings, ask: bool
    ) -> None:
        settings = Settings(default_configuration_address=address, shipped_configuration_address=shipped)

        assert follow_shipped_address(settings) == (expected, ask)
        assert follow_shipped_address(expected) == (expected, False)
