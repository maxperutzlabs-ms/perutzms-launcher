"""Reading the built-in and user definition files into the resolved configuration."""

from __future__ import annotations

from importlib.resources import as_file, files
from pathlib import Path

from perutzms_launcher import system
from perutzms_launcher.definitions import DefinitionFile, Level, load_definition_file
from perutzms_launcher.errors import DefinitionError
from perutzms_launcher.merge import Configuration, merge_definitions


def load_configuration() -> Configuration:
    """Read the built-in and the user definition files and merge them.

    The user files are every `*.toml` file in the folder `definitions` inside the
    user configuration directory. A missing folder means that there are no user
    files. A user file that cannot be read or is
    invalid is skipped and reported in the problems, so that the other files still
    apply.

    Returns:
        The resolved configuration.
    """
    loaded = [_load_built_in()]
    problems: list[DefinitionError] = []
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


def _load_built_in() -> DefinitionFile:
    with as_file(files("perutzms_launcher") / "built_in.toml") as path:
        return load_definition_file(path, Level.BUILT_IN)
