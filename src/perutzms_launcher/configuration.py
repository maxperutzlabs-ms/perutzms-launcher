"""The default configuration and the user definition files.

The default configuration is the accepted download, if there is one, and
otherwise the file that ships with the launcher. A download is compared with the
default configuration in use, and stored when it is accepted.
"""

from __future__ import annotations

import http.client
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass
from importlib.resources import as_file, files
from pathlib import Path
from urllib.parse import urlsplit

from perutzms_launcher import system
from perutzms_launcher.definitions import (
    DefinitionFile,
    Level,
    load_definition_file,
    parse_definition_file,
)
from perutzms_launcher.errors import (
    TRY_AGAIN,
    DefaultConfigurationError,
    DefinitionError,
    SettingsError,
)
from perutzms_launcher.files import replace_file
from perutzms_launcher.merge import (
    Configuration,
    ConfigurationChanges,
    describe_changes,
    merge_definitions,
)
from perutzms_launcher.settings import Settings, find_address_problem, save_settings

_FILE_NAME = "default_configuration.toml"
_MAX_DOWNLOAD_SIZE = 1_000_000
_TIMEOUT = 10

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DownloadedConfiguration:
    """A downloaded default configuration, compared with the one in use.

    The download is new if it differs from the default configuration in use,
    also only in the order of the tools, or if the accepted download in use
    cannot be used. The caller accepts a new download that needs no
    confirmation without asking the user.

    Attributes:
        address: The address that the file was downloaded from, as requested.
        content: The downloaded file, which accepting stores as it is.
        is_new: Whether the download differs from the default configuration in
            use.
        changes: The changes against the default configuration in use.
    """

    address: str
    content: bytes
    is_new: bool
    changes: ConfigurationChanges


def load_configuration() -> Configuration:
    """Read the default configuration and the user definition files and merge them.

    The default configuration is the one that `load_default_configuration()`
    returns, and its problem, if any, is reported in the problems.

    The user files are every `*.toml` file in the folder `definitions` inside the
    user configuration directory. A missing folder means that there are no user
    files. A user file that cannot be read or is invalid is skipped and reported
    in the problems, so that the other files still apply.

    Returns:
        The resolved configuration.
    """
    default_configuration, problem = load_default_configuration()
    problems = [] if problem is None else [problem]
    loaded = [default_configuration]
    for path in sorted(user_definitions_directory().glob("*.toml")):
        try:
            loaded.append(load_definition_file(path, Level.USER))
        except DefinitionError as error:
            problems.append(error)
    configuration = merge_definitions(loaded)
    return Configuration(
        packages=configuration.packages,
        problems=(*problems, *configuration.problems),
    )


def load_default_configuration() -> tuple[DefinitionFile, DefinitionError | None]:
    """Read the default configuration in use.

    It is the accepted download, if there is one, and otherwise the file that
    ships with the launcher. An accepted download that cannot be read, is
    invalid, or is not usable on its own is logged, and the shipped file is used
    instead.

    Returns:
        The default configuration in use, and the problem with the accepted
        download if the shipped file is used instead of it, otherwise None.
    """
    path = accepted_default_configuration_path()
    if not path.is_file():
        return load_shipped_default_configuration(), None
    try:
        accepted = load_definition_file(path, Level.DEFAULT)
        _check_usable(accepted)
    except DefinitionError as error:
        _logger.warning("Accepted default configuration not used: %s", error)
        return load_shipped_default_configuration(), DefinitionError(
            f"The list of tools downloaded earlier ('{path}') cannot be read, or "
            "is not valid for this version of the launcher. The launcher uses the "
            "list of tools that it comes with, until a valid one is downloaded "
            "and accepted. If the launcher offers an update, install "
            "it.",
            paths=[path],
        )
    return accepted, None


def download_default_configuration(address: str) -> DownloadedConfiguration:
    """Download a default configuration and compare it with the one in use.

    The download must be a definition file that is usable on its own: merged
    alone, it gives at least one package and no problems. Each network operation
    may take 10 seconds, and the file may have 1 MB.

    Args:
        address: The address to download from.

    Returns:
        The download and its changes against the default configuration in use.

    Raises:
        DefaultConfigurationError: If the address is not a public `https`
            address, if the download fails or ends at an address that is not
            `https`, or if the file is too large or not a usable definition file.
    """
    if (problem := find_address_problem(address)) is not None:
        raise DefaultConfigurationError(problem)
    content = _download(address)
    try:
        new = parse_definition_file(
            content, Path(urlsplit(address).path.rpartition("/")[2]), Level.DEFAULT
        )
        _check_usable(new)
    except DefinitionError as error:
        _logger.warning("Default configuration from %s not used: %s", address, error)
        raise _not_a_configuration_error(address) from error

    in_use, problem = load_default_configuration()
    changes = describe_changes(in_use, new)
    is_new = (
        problem is not None
        or bool(changes.descriptions)
        or _order(in_use) != _order(new)
    )
    return DownloadedConfiguration(
        address=address, content=content, is_new=is_new, changes=changes
    )


def accept_default_configuration(
    download: DownloadedConfiguration, settings: Settings
) -> Settings:
    """Store a downloaded default configuration, and its address in the settings.

    The stored file applies from the next time the configuration is loaded.

    The settings are saved only if the download comes from another address than
    the one in use. They are saved first: if the file then cannot be stored, a
    later start of the launcher downloads it again from the new address. The
    other way round, it would offer the old list of tools again.

    Args:
        download: The download to store, as it is.
        settings: The settings in use.

    Returns:
        The settings in use with the address of the download.

    Raises:
        DefaultConfigurationError: If the address or the file cannot be stored.
            The default configuration in use stays as it is.
    """
    if download.address != settings.default_configuration_address_in_use:
        settings = settings.with_default_configuration_address(download.address)
        try:
            save_settings(settings)
        except SettingsError as error:
            raise DefaultConfigurationError(
                "The launcher keeps the list of tools that it has, because the "
                f"address of the new list cannot be saved. {error}"
            ) from error
    path = accepted_default_configuration_path()
    try:
        replace_file(path, download.content)
    except OSError as error:
        _logger.warning("Default configuration not stored in %s", path, exc_info=True)
        raise DefaultConfigurationError(
            f"The new list of tools cannot be saved in '{path}'. Check "
            f"that you have access to the folder. {TRY_AGAIN}"
        ) from error
    _logger.info("Default configuration from %s accepted", download.address)
    return settings


def user_definitions_directory() -> Path:
    """Return the folder that holds the user definition files, without creating it."""
    return system.user_config_directory() / "definitions"


def accepted_default_configuration_path() -> Path:
    """Return the path of the accepted download of the default configuration.

    The file exists only once the user has accepted a download.
    """
    return system.user_config_directory() / _FILE_NAME


def load_shipped_default_configuration() -> DefinitionFile:
    """Read the default configuration that ships with the launcher."""
    with as_file(files("perutzms_launcher") / _FILE_NAME) as path:
        return load_definition_file(path, Level.DEFAULT)


def _check_usable(file: DefinitionFile) -> None:
    configuration = merge_definitions([file])
    if configuration.problems:
        raise configuration.problems[0]
    if not configuration.packages:
        raise DefinitionError(
            f"The definition file '{file.path}' defines no package.",
            paths=[file.path],
        )


def _download(address: str) -> bytes:
    try:
        with urllib.request.urlopen(address, timeout=_TIMEOUT) as response:
            final_scheme = urlsplit(response.url).scheme
            content = response.read(_MAX_DOWNLOAD_SIZE + 1)
    except urllib.error.HTTPError as error:
        _logger.warning(
            "Default configuration not downloaded from %s: %s", address, error
        )
        if error.code in {404, 410}:
            raise DefaultConfigurationError(
                f"There is no file at the address {address!r}. Check the address "
                "of the list of tools. The launcher can only download public "
                "files."
            ) from error
        raise _connection_error(address) from error
    except (OSError, http.client.HTTPException) as error:
        _logger.warning(
            "Default configuration not downloaded from %s: %r", address, error
        )
        raise _connection_error(address) from error
    if final_scheme != "https":
        _logger.warning(
            "Default configuration from %s not used: forwarded to a %r address",
            address,
            final_scheme,
        )
        raise DefaultConfigurationError(
            f"The address {address!r} forwards to an address that does not start "
            "with 'https://', so the launcher does not use the file. Check the "
            "address of the list of tools."
        )
    if len(content) > _MAX_DOWNLOAD_SIZE:
        _logger.warning(
            "Default configuration from %s not used: larger than %d bytes",
            address,
            _MAX_DOWNLOAD_SIZE,
        )
        raise _not_a_configuration_error(address)
    return content


def _order(file: DefinitionFile) -> list[tuple[str, list[str]]]:
    return [
        (package_id, list(package.get("applications", {})))
        for package_id, package in file.packages.items()
    ]


def _connection_error(address: str) -> DefaultConfigurationError:
    return DefaultConfigurationError(
        f"The list of tools cannot be downloaded from {address!r}. Check that "
        "this computer is connected to the internet. Until then, the launcher "
        f"keeps the list of tools that it has. {TRY_AGAIN}"
    )


def _not_a_configuration_error(address: str) -> DefaultConfigurationError:
    return DefaultConfigurationError(
        f"The file at the address {address!r} is not a list of tools that this "
        "version of the launcher can use. If the address is the page of a "
        "file on GitHub, use the address of the file itself: open the page and "
        "click 'Raw'. If the launcher offers an update, install it."
    )
