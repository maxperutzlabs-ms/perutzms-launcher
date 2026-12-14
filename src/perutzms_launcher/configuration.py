"""Reading the default and user definition files into the resolved configuration."""

from __future__ import annotations

import logging
from importlib.resources import as_file, files
from pathlib import Path

from perutzms_launcher import system
from perutzms_launcher.definitions import DefinitionFile, Level, load_definition_file
from perutzms_launcher.errors import DefinitionError
from perutzms_launcher.merge import Configuration, merge_definitions

_FILE_NAME = "default_configuration.toml"

_logger = logging.getLogger(__name__)


def load_configuration() -> Configuration:
    """Read the default configuration and the user definition files and merge them.

    The default configuration is the accepted download, if there is one, and
    otherwise the file that ships with the launcher. An accepted download that
    cannot be read or is invalid is reported in the problems, and the shipped
    file applies instead.

    The user files are every `*.toml` file in the folder `definitions` inside the
    user configuration directory. A missing folder means that there are no user
    files. A user file that cannot be read or is invalid is skipped and reported
    in the problems, so that the other files still apply.

    Returns:
        The resolved configuration.
    """
    problems: list[DefinitionError] = []
    try:
        loaded = [_load_default_configuration()]
    except DefinitionError as error:
        problems.append(error)
        loaded = [_load_shipped_default_configuration()]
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


def user_definitions_directory() -> Path:
    """Return the folder that holds the user definition files, without creating it."""
    return system.user_config_directory() / "definitions"


def accepted_default_configuration_path() -> Path:
    """Return the path of the accepted download of the default configuration.

    The file exists only once the user has accepted a download.
    """
    return system.user_config_directory() / _FILE_NAME


def _load_default_configuration() -> DefinitionFile:
    path = accepted_default_configuration_path()
    if not path.is_file():
        return _load_shipped_default_configuration()
    try:
        return load_definition_file(path, Level.DEFAULT)
    except DefinitionError as error:
        _logger.warning("Accepted default configuration not used: %s", error)
        raise DefinitionError(
            f"The default configuration downloaded earlier ('{path}') cannot be "
            "read, or is not valid for this version of the launcher. The launcher "
            "uses the default configuration that it comes with instead. If the "
            "launcher offers an update, install it.",
            paths=[path],
        ) from error


def _load_shipped_default_configuration() -> DefinitionFile:
    with as_file(files("perutzms_launcher") / _FILE_NAME) as path:
        return load_definition_file(path, Level.DEFAULT)
