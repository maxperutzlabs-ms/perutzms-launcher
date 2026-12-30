"""The default configuration and the user definition files.

The default configuration is the accepted download, if there is one, and
otherwise the file that ships with the launcher. A download is compared with the
default configuration in use, and stored when it is accepted.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from importlib.resources import as_file, files
from pathlib import Path
from urllib.parse import urlsplit

from perutzms_launcher import system
from perutzms_launcher.definitions import (
    DefinitionFile,
    Level,
    find_address_problem,
    load_definition_file,
    parse_definition_file,
)
from perutzms_launcher.download import download_file
from perutzms_launcher.errors import (
    TRY_AGAIN,
    DefaultConfigurationError,
    DefinitionError,
    DownloadError,
    DownloadProblem,
    SettingsError,
)
from perutzms_launcher.files import replace_file
from perutzms_launcher.merge import (
    Configuration,
    ConfigurationChanges,
    describe_changes,
    merge_definitions,
)
from perutzms_launcher.settings import Settings, save_settings

_FILE_NAME = "default_configuration.toml"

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
        cooldowns=configuration.cooldowns,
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
    try:
        content = download_file(address)
    except DownloadError as error:
        raise _download_error(address, error.problem) from error
    try:
        new = parse_definition_file(
            content, Path(urlsplit(address).path.rpartition("/")[2]), Level.DEFAULT
        )
        _check_usable(new)
    except DefinitionError as error:
        _logger.warning("Default configuration from %s not used: %s", address, error)
        is_toml = not isinstance(
            error.__cause__, (UnicodeDecodeError, tomllib.TOMLDecodeError)
        )
        raise _not_a_configuration_error(
            address, str(error), is_toml=is_toml
        ) from error

    in_use, problem = load_default_configuration()
    changes = describe_changes(in_use, new)
    is_new = problem is not None or bool(changes.tools) or _order(in_use) != _order(new)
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
    for change in download.changes.tools:
        _logger.info("Tool list: %s", change.sentence)
    return settings


def user_definitions_directory() -> Path:
    """Return the folder that holds the user definition files, without creating it."""
    return system.user_config_directory() / "definitions"


def create_user_definitions_directory() -> Path:
    """Create the folder for the user definition files if it does not exist.

    Returns:
        The path of the folder.

    Raises:
        DefinitionError: If the folder cannot be created.
    """
    path = user_definitions_directory()
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        _logger.warning("Folder %s not created", path, exc_info=True)
        raise DefinitionError(
            f"The folder '{path}' for your definition files cannot be created. "
            "Check that you have access to the folder that contains it, and that "
            "there is no file with the same name.",
            paths=[path],
        ) from error
    return path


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


def _download_error(
    address: str, problem: DownloadProblem
) -> DefaultConfigurationError:
    match problem:
        case DownloadProblem.NOT_FOUND:
            return DefaultConfigurationError(
                f"There is no file at the address {address!r}. Check the address "
                "of the list of tools. The launcher can only download public "
                "files."
            )
        case DownloadProblem.NO_CONNECTION:
            return DefaultConfigurationError(
                f"The list of tools cannot be downloaded from {address!r}. Check "
                "that this computer is connected to the internet. Until then, the "
                f"launcher keeps the list of tools that it has. {TRY_AGAIN}"
            )
        case DownloadProblem.NOT_HTTPS:
            return DefaultConfigurationError(
                f"The address {address!r} forwards to an address that does not "
                "start with 'https://', so the launcher does not use the file. "
                "Check the address of the list of tools."
            )
        case DownloadProblem.TOO_LARGE:
            return _not_a_configuration_error(address)


def _order(file: DefinitionFile) -> list[tuple[str, list[str]]]:
    return [
        (package_id, list(package.get("applications", {})))
        for package_id, package in file.packages.items()
    ]


def _not_a_configuration_error(
    address: str, reason: str | None = None, *, is_toml: bool = True
) -> DefaultConfigurationError:
    start = (
        f"The file at the address {address!r} is not a list of tools that this "
        "version of the launcher can use."
    )
    if reason is None:
        return DefaultConfigurationError(
            f"{start} If the address is the page of a file on GitHub, use the "
            "address of the file itself: open the page and click 'Raw'. If the "
            "launcher offers an update, install it."
        )
    if is_toml:
        return DefaultConfigurationError(
            f"{start} The launcher checked the file as the default configuration "
            f"and found: {reason} If the launcher offers an update, install it."
        )
    return DefaultConfigurationError(
        f"{start} If the address is the page of a file on GitHub, use the "
        f"address of the file itself: open the page and click 'Raw'. Otherwise, "
        f"correct the file: {reason} If the launcher offers an update, install it."
    )
