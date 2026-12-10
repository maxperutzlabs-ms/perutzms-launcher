"""The launcher's settings, kept in a TOML file in the user configuration directory.

Only the launcher writes the settings file; users change the settings in the
launcher. So a file that cannot be read or holds an invalid value is not
reported to the user: it gives the defaults, is logged, and is overwritten at
the next change.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

import tomli_w

from perutzms_launcher import system

_FILE_NAME = "settings.toml"

_logger = logging.getLogger(__name__)


class Placement(StrEnum):
    """Where the launcher is shown."""

    LEFT = "left"
    """A strip at the left edge of the primary screen, centred vertically."""
    BOTTOM = "bottom"
    """A strip at the bottom edge of the primary screen, centred horizontally."""
    WINDOW = "window"
    """A normal window with a title bar."""


@dataclass(frozen=True)
class Settings:
    """The launcher's settings.

    Attributes:
        placement: Where the launcher is shown.
    """

    placement: Placement = Placement.LEFT


def load_settings() -> Settings:
    """Read the settings file.

    A missing file gives the defaults. A file that cannot be read gives the
    defaults, and an invalid value gives the default of that setting; both are
    logged. Unknown keys are ignored.

    Returns:
        The settings.
    """
    path = _settings_path()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return Settings()
    except OSError, ValueError:
        _logger.warning(
            "Settings file %s cannot be read, using defaults", path, exc_info=True
        )
        return Settings()
    try:
        placement = Placement(data.get("placement", Placement.LEFT))
    except ValueError:
        _logger.warning(
            "Invalid placement %r in settings file %s, using %r",
            data["placement"],
            path,
            Placement.LEFT.value,
        )
        placement = Placement.LEFT
    return Settings(placement=placement)


def save_settings(settings: Settings) -> None:
    """Write the settings file, and create its folder if needed.

    Keys that the file held but the launcher does not know are dropped. A file
    that cannot be written is logged, and the settings apply until the launcher
    quits.

    Args:
        settings: The settings to write.
    """
    path = _settings_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            tomli_w.dumps({"placement": settings.placement.value}), encoding="utf-8"
        )
    except OSError:
        _logger.warning("Settings file %s cannot be written", path, exc_info=True)


def _settings_path() -> Path:
    return system.user_config_directory() / _FILE_NAME
