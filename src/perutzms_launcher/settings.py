"""The launcher's settings, kept in a TOML file in the user configuration directory.

Only the launcher writes the settings file; users change the settings in the
launcher. So a file that cannot be read or holds an invalid value is not
reported to the user: it gives the defaults, is logged, and is overwritten at
the next change.
"""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

import tomli_w
from packaging.utils import canonicalize_name

from perutzms_launcher import system
from perutzms_launcher.cooldown import DEFAULT_COOLDOWN, is_valid_cooldown
from perutzms_launcher.definitions import has_valid_port, is_url, is_valid_name
from perutzms_launcher.errors import SettingsError
from perutzms_launcher.files import replace_file

_FILE_NAME = "settings.toml"
_COOLDOWN_NOT_SET = "not set"

# Released launchers keep downloading from this address for years. If the file
# moves, keep a copy at this address, too.
DEFAULT_CONFIGURATION_ADDRESS = (
    "https://raw.githubusercontent.com/maxperutzlabs-ms/perutzms-launcher/main/"
    "src/perutzms_launcher/default_configuration.toml"
)
"""The address of the default configuration that ships with the launcher."""

_logger = logging.getLogger(__name__)


class Placement(StrEnum):
    """Where the launcher is shown."""

    LEFT = "left"
    """A strip at the left edge of the screen, centred vertically."""
    RIGHT = "right"
    """A strip at the right edge of the screen, centred vertically."""
    BOTTOM = "bottom"
    """A strip at the bottom edge of the screen, centred horizontally."""
    WINDOW = "window"
    """A normal window with a title bar."""


class Behaviour(StrEnum):
    """How the strip behaves relative to other windows at a screen edge."""

    NORMAL = "normal"
    """Normal window order: other windows can cover the strip."""
    ON_TOP = "on_top"
    """Stay above other windows."""
    AUTO_HIDE = "auto_hide"
    """Stay above other windows, collapsed to an edge line until hovered."""


class IconSize(StrEnum):
    """How large the icons in the strip are."""

    MEDIUM = "medium"
    LARGE = "large"


@dataclass(frozen=True)
class Settings:
    """The launcher's settings.

    Attributes:
        placement: Where the launcher is shown.
        default_configuration_address: Address of the default configuration,
            written when the user accepts a download from it or chooses it. None
            for the address that ships with the launcher.
        shipped_configuration_address: The address that shipped with the
            launcher when `default_configuration_address` was written, or None.
            A later launcher with another shipped address uses it to tell an
            address of the user's own from its old default.
        screen: Identifier of the screen to show the launcher on, or None for
            the primary screen.
        behaviour: How the strip behaves relative to other windows at a screen
            edge. Ignored in the `'window'` placement.
        cooldown: The general release cooldown in days, or None for "not set":
            the launcher passes no general cooldown, and `uv` uses its own
            settings.
        package_cooldowns: The release cooldowns of single packages in days, keyed
            by canonical package name. Holds only what the user has set.
        postponed_update: The version of the launcher for which the user chose
            "Later", or None.
        icon_size: How large the icons in the strip are.
    """

    placement: Placement = Placement.LEFT
    default_configuration_address: str | None = None
    shipped_configuration_address: str | None = None
    screen: str | None = None
    behaviour: Behaviour = Behaviour.NORMAL
    cooldown: int | None = DEFAULT_COOLDOWN
    package_cooldowns: Mapping[str, int] = field(default_factory=dict)
    postponed_update: str | None = None
    icon_size: IconSize = IconSize.MEDIUM

    @property
    def default_configuration_address_in_use(self) -> str:
        """The address to download the default configuration from."""
        return self.default_configuration_address or DEFAULT_CONFIGURATION_ADDRESS

    def with_default_configuration_address(self, address: str) -> Settings:
        """Return the settings with another address of the default configuration.

        The address that ships with this launcher is kept with it.
        """
        return replace(
            self,
            default_configuration_address=address,
            shipped_configuration_address=DEFAULT_CONFIGURATION_ADDRESS,
        )


def is_first_start() -> bool:
    """Return whether the launcher has never saved its settings.

    Only a missing settings file counts, not one that cannot be read, because
    `load_settings()` returns the defaults for both.
    """
    return not _settings_path().exists()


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
    address = data.get("default_configuration_address")
    if address is not None and (
        not isinstance(address, str) or find_address_problem(address) is not None
    ):
        _logger.warning(
            "Invalid default configuration address in settings file %s, "
            "using the launcher's own",
            path,
        )
        address = None
    shipped = data.get("shipped_configuration_address")
    if shipped is not None and not isinstance(shipped, str):
        _logger.warning(
            "Invalid shipped configuration address in settings file %s, ignored",
            path,
        )
        shipped = None
    screen = data.get("screen")
    if screen is not None and (not isinstance(screen, str) or not screen.strip()):
        _logger.warning(
            "Invalid screen %r in settings file %s, using the primary screen",
            screen,
            path,
        )
        screen = None
    try:
        behaviour = Behaviour(data.get("behaviour", Behaviour.NORMAL))
    except ValueError:
        _logger.warning(
            "Invalid behaviour %r in settings file %s, using %r",
            data["behaviour"],
            path,
            Behaviour.NORMAL.value,
        )
        behaviour = Behaviour.NORMAL
    cooldown = data.get("cooldown", DEFAULT_COOLDOWN)
    if cooldown == _COOLDOWN_NOT_SET:
        cooldown = None
    elif not is_valid_cooldown(cooldown):
        _logger.warning(
            "Invalid cooldown %r in settings file %s, using %d days",
            cooldown,
            path,
            DEFAULT_COOLDOWN,
        )
        cooldown = DEFAULT_COOLDOWN
    postponed_update = data.get("postponed_update")
    if postponed_update is not None and not isinstance(postponed_update, str):
        _logger.warning(
            "Invalid postponed update %r in settings file %s, ignored",
            postponed_update,
            path,
        )
        postponed_update = None
    try:
        icon_size = IconSize(data.get("icon_size", IconSize.MEDIUM))
    except ValueError:
        _logger.warning(
            "Invalid icon size %r in settings file %s, using %r",
            data["icon_size"],
            path,
            IconSize.MEDIUM.value,
        )
        icon_size = IconSize.MEDIUM
    return Settings(
        placement=placement,
        default_configuration_address=address,
        shipped_configuration_address=shipped,
        screen=screen,
        behaviour=behaviour,
        cooldown=cooldown,
        package_cooldowns=_read_package_cooldowns(data, path),
        postponed_update=postponed_update,
        icon_size=icon_size,
    )


def save_settings(settings: Settings) -> None:
    """Write the settings file, and create its folder if needed.

    Keys that the file held but the launcher does not know are dropped. The file
    is replaced at once, so that a crash cannot leave half of it.

    Args:
        settings: The settings to write.

    Raises:
        SettingsError: If the file cannot be written. The old file stays as it
            is.
    """
    path = _settings_path()
    data: dict[str, Any] = {
        "placement": settings.placement.value,
        "behaviour": settings.behaviour.value,
        "icon_size": settings.icon_size.value,
    }
    if settings.default_configuration_address is not None:
        data["default_configuration_address"] = settings.default_configuration_address
    if settings.shipped_configuration_address is not None:
        data["shipped_configuration_address"] = settings.shipped_configuration_address
    if settings.screen is not None:
        data["screen"] = settings.screen
    if settings.cooldown is None:
        data["cooldown"] = _COOLDOWN_NOT_SET
    elif settings.cooldown != DEFAULT_COOLDOWN:
        data["cooldown"] = settings.cooldown
    if settings.postponed_update is not None:
        data["postponed_update"] = settings.postponed_update
    if settings.package_cooldowns:
        data["package_cooldowns"] = dict(settings.package_cooldowns)
    try:
        replace_file(path, tomli_w.dumps(data).encode("utf-8"))
    except OSError as error:
        _logger.warning("Settings file %s cannot be written", path, exc_info=True)
        raise SettingsError(
            f"The launcher's settings cannot be saved in '{path}'. Check that you "
            "have access to the folder and that the file is not write-protected."
        ) from error


class FollowedAddress(NamedTuple):
    """The result of `follow_shipped_address()`.

    Attributes:
        settings: The settings to use.
        ask_user: Whether to ask the user whether to switch from their address to
            `DEFAULT_CONFIGURATION_ADDRESS`. It does not say whether the settings
            changed.
    """

    settings: Settings
    ask_user: bool


def follow_shipped_address(settings: Settings) -> FollowedAddress:
    """Follow a new address of the default configuration that ships with the launcher.

    An address in the settings that equals the address shipped when it was
    written, or the new one, is not a choice of the user's own: it becomes the
    new address. Another address stays, and the caller asks the user whether to
    switch. Either way, the new shipped address is kept, so that the user is
    asked once per new address. The caller saves the settings if they changed.

    Args:
        settings: The settings as read from the file.

    Returns:
        The settings to use, and whether to ask the user whether to switch from
        their address to `DEFAULT_CONFIGURATION_ADDRESS`.
    """
    address = settings.default_configuration_address
    shipped = settings.shipped_configuration_address
    if address is None or shipped in (None, DEFAULT_CONFIGURATION_ADDRESS):
        return FollowedAddress(settings, ask_user=False)
    own = address not in (shipped, DEFAULT_CONFIGURATION_ADDRESS)
    if own:
        _logger.info(
            "The launcher ships the new default configuration address %s, asking "
            "whether to switch from %s",
            DEFAULT_CONFIGURATION_ADDRESS,
            address,
        )
    elif address != DEFAULT_CONFIGURATION_ADDRESS:
        _logger.info(
            "Default configuration address changed to the launcher's new one, %s",
            DEFAULT_CONFIGURATION_ADDRESS,
        )
    settings = settings.with_default_configuration_address(
        address if own else DEFAULT_CONFIGURATION_ADDRESS
    )
    return FollowedAddress(settings, ask_user=own)


def find_address_problem(address: str) -> str | None:
    """Return what makes an address unusable for the default configuration, if anything.

    The address must be a public `https` address of ASCII characters, without a
    user name, password, query or fragment. Addresses are logged, so these rules
    keep access tokens, such as the `?token=` of a private GitHub file, out of
    the log.

    Args:
        address: The address to check.

    Returns:
        What is wrong, as a message for the user, or None if the address can be
        used.
    """
    if not address.isascii():
        return (
            f"The address {address!r} contains characters that an address cannot "
            "have, such as letters with accents. Copy the address from the address "
            "bar of the browser, which writes such characters with '%'."
        )
    if not is_url(address, {"https"}) or not has_valid_port(address):
        return (
            f"The address {address!r} is not a web address that starts with "
            "'https://'. Enter the full address of the file."
        )
    if "@" in urlsplit(address).netloc or "?" in address or "#" in address:
        return (
            "The address must not contain a user name, password, '?' or '#'. The "
            "launcher can only download public files, without a sign-in."
        )
    return None


def _read_package_cooldowns(data: Mapping[str, Any], path: Path) -> dict[str, int]:
    table = data.get("package_cooldowns", {})
    if not isinstance(table, dict):
        _logger.warning("Invalid package cooldowns in settings file %s, ignored", path)
        return {}
    cooldowns: dict[str, int] = {}
    for name, days in table.items():
        if is_valid_name(name) and is_valid_cooldown(days):
            cooldowns[canonicalize_name(name)] = days
        else:
            _logger.warning(
                "Invalid cooldown %r of the package %r in settings file %s, ignored",
                days,
                name,
                path,
            )
    return cooldowns


def _settings_path() -> Path:
    return system.user_config_directory() / _FILE_NAME
