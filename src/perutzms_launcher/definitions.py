"""Package definitions: loading definition files and validating packages.

A definition file is TOML. Its `packages` table holds one table per package ID, and
each package holds an `applications` table with one table per application ID. The
default configuration can also hold a `cooldowns` table with the release cooldowns of
PyPI packages. The format is documented for users in `docs/configuration.md`.

Validation runs in two stages, because a file may set only some fields of a package
that another file defines. `load_definition_file()` checks the type and form of every
field that is present. `build_package()` checks that a package is complete after the
files have been merged, and returns its definition.
"""

from __future__ import annotations

import io
import re
import tomllib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from pathlib import Path
from typing import Any, NoReturn
from urllib.parse import urlsplit

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.utils import InvalidName, canonicalize_name

from perutzms_launcher.cooldown import MAXIMUM_COOLDOWN, is_valid_cooldown
from perutzms_launcher.errors import DefinitionError


class Level(IntEnum):
    """Priority level of a definition file. A higher level overrides a lower one."""

    DEFAULT = 0
    USER = 1


class Source(StrEnum):
    """Source that a package is installed from."""

    PYPI = "pypi"
    GIT = "git"


@dataclass(frozen=True)
class ApplicationDefinition:
    """Definition of one application of a package.

    Attributes:
        id: Application ID, unique within its package.
        name: Name shown in the launcher.
        entry_point: Name of the executable to launch. None for an install-only
            application, which has nothing to launch.
        description: Description shown in the launcher, or None.
        visible: Whether the launcher shows the application.
        documentation: Web address of the documentation, or None.
        icon: Web address of the icon for the light mode, or None. If the
            definition has only an address for the dark mode, it is that one.
        icon_dark: Web address of the icon for the dark mode, or None. If the
            definition has only an address for the light mode, it is that one.
    """

    id: str
    name: str
    entry_point: str | None
    description: str | None
    visible: bool
    documentation: str | None
    icon: str | None
    icon_dark: str | None


@dataclass(frozen=True)
class PackageDefinition:
    """Complete definition of a package and its applications.

    Attributes:
        id: Package ID, which identifies the package across definition files.
        distribution: Name of the Python package that `uv` installs.
        source: Source that the package is installed from.
        url: Address of the git repository. None for a PyPI source.
        tag: Release tag of the git repository to install. None for a PyPI
            source, and for a git source that follows the newest release tag.
        extras: Extras to install, as written in the definition.
        version: Version constraint, or None. For a git source, it limits the
            release tags to follow, and is None if `tag` is set.
        applications: Applications of the package, keyed by application ID.
    """

    id: str
    distribution: str
    source: Source
    url: str | None
    tag: str | None
    extras: tuple[str, ...]
    version: SpecifierSet | None
    applications: Mapping[str, ApplicationDefinition]

    @property
    def follows_tags(self) -> bool:
        """Whether the package is a git source that follows the newest release tag."""
        return self.source == Source.GIT and self.tag is None


@dataclass(frozen=True)
class DefinitionFile:
    """Package fields and release cooldowns as set in one definition file.

    Attributes:
        path: Path of the definition file.
        level: Priority level of the definition file.
        packages: Fields set in the file, keyed by package ID. The `applications`
            entry of a package holds the fields of each application, keyed by
            application ID. Only the fields that the file sets are present.
        cooldowns: Release cooldowns in days, keyed by canonical name of the PyPI
            package. Always empty for a file of the user.
    """

    path: Path
    level: Level
    packages: Mapping[str, Mapping[str, Any]]
    cooldowns: Mapping[str, int] = field(default_factory=dict)

    @property
    def display_name(self) -> str:
        """Name of the file in messages for the user.

        The default configuration is named as such, because users do not edit it:
        its path points into the installation of the launcher or to a stored
        download.
        """
        if self.level == Level.DEFAULT:
            return "the default configuration"
        return f"'{self.path}'"


def load_definition_file(path: Path, level: Level) -> DefinitionFile:
    """Read a definition file and check the form of every field it sets.

    Fields that are missing are not an error, because another definition file can
    set them. `build_package()` checks completeness after merging.

    Args:
        path: Path of the definition file.
        level: Priority level of the definition file.

    Returns:
        The package fields and release cooldowns that the file sets.

    Raises:
        DefinitionError: If the file cannot be read or is not UTF-8 text.
        DefinitionError: If the file is not valid TOML.
        DefinitionError: If the file contains an unknown field, or a field with a
            value of the wrong type or form.
        DefinitionError: If a file of the user sets release cooldowns.
    """
    try:
        content = path.read_bytes()
    except OSError as error:
        raise DefinitionError(
            f"The definition file '{path}' cannot be read. "
            "Check that it exists and that you have access to it.",
            paths=[path],
        ) from error
    return parse_definition_file(content, path, level)


def parse_definition_file(content: bytes, path: Path, level: Level) -> DefinitionFile:
    """Check the content of a definition file, as `load_definition_file()` does.

    For content that is not read from a file, such as a download. Line breaks
    are read as from a file.

    Args:
        content: The content of the definition file.
        path: Path of the definition file, named in the messages.
        level: Priority level of the definition file.

    Returns:
        The package fields and release cooldowns that the content sets.

    Raises:
        DefinitionError: If the content is not UTF-8 text (chaining the
            `UnicodeDecodeError`).
        DefinitionError: If the content is not valid TOML (chaining the
            `tomllib.TOMLDecodeError`).
        DefinitionError: If the content contains an unknown field, or a field with
            a value of the wrong type or form.
        DefinitionError: If the content of a file of the user sets release
            cooldowns.
    """
    try:
        text = io.TextIOWrapper(io.BytesIO(content), encoding="utf-8-sig").read()
        data = tomllib.loads(text)
    except UnicodeDecodeError as error:
        raise DefinitionError(
            f"The definition file '{path}' is not saved as UTF-8 text. "
            "Save it again with the encoding UTF-8.",
            paths=[path],
        ) from error
    except tomllib.TOMLDecodeError as error:
        raise DefinitionError(
            f"The definition file '{path}' has a syntax error: {error}. "
            "Correct the file as described in the configuration documentation.",
            paths=[path],
        ) from error
    _check_top_level(data, path, level)
    return DefinitionFile(
        path=path,
        level=level,
        packages=_check_packages(data, path),
        cooldowns=_check_cooldowns(data, path),
    )


def build_package(
    package_id: str, fields: Mapping[str, Any], files: Iterable[DefinitionFile]
) -> PackageDefinition:
    """Check that a package is complete and return its definition.

    Args:
        package_id: ID of the package.
        fields: Fields of the package, merged from all definition files and checked
            by `load_definition_file()`.
        files: Definition files that set fields of the package. The error message
            names them.

    Returns:
        The definition of the package. Applications without `visible` are visible.
        An `icon` that is a name and not an address counts as not set.

    Raises:
        DefinitionError: If `distribution` or `source` is missing.
        DefinitionError: If a git source lacks `url`, or has both `tag` and
            `version`.
        DefinitionError: If a PyPI source has `url` or `tag`.
        DefinitionError: If the package has no application, or an application has
            no `name`.
    """
    files = tuple(files)
    problem = find_package_problem(fields)
    if problem is not None:
        names = ", ".join(file.display_name for file in files)
        raise DefinitionError(
            f"The package {package_id!r} cannot be used, because its definition is "
            f"incomplete or contradictory (definition files: {names}). {problem}",
            paths=[file.path for file in files],
        )

    version = fields.get("version")
    return PackageDefinition(
        id=package_id,
        distribution=fields["distribution"],
        source=Source(fields["source"]),
        url=fields.get("url"),
        tag=fields.get("tag"),
        extras=tuple(fields.get("extras", ())),
        version=None if version is None else SpecifierSet(version),
        applications={
            application_id: _build_application(application_id, application)
            for application_id, application in fields["applications"].items()
        },
    )


def canonical_extras(extras: Iterable[str]) -> frozenset[str]:
    """Return extras as a set of canonical names, to compare them by meaning.

    Order and spelling do not matter: `["GUI", "Cli_Tools"]` and
    `["cli-tools", "gui"]` give the same set.
    """
    return frozenset(canonicalize_name(extra) for extra in extras)


def is_valid_name(value: Any) -> bool:
    """Return whether a value is a valid name of a Python package or an extra."""
    if not isinstance(value, str):
        return False
    try:
        canonicalize_name(value, validate=True)
    except InvalidName:
        return False
    return True


def is_url(value: Any, schemes: set[str]) -> bool:
    """Return whether a value is a web address with one of the schemes and a host."""
    if not isinstance(value, str) or _has_space(value):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in schemes and bool(parts.netloc)


def has_valid_port(url: str) -> bool:
    """Return whether a web address has no port or one that is a valid number."""
    try:
        _ = urlsplit(url).port
    except ValueError:
        return False
    return True


def find_address_problem(address: str) -> str | None:
    """Return what makes an address unusable for a download, if anything.

    For the files that the launcher downloads from an address that a user or a
    definition file gives: a default configuration or the icon of a tool.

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
            "'https://'. Enter the full address."
        )
    if "@" in urlsplit(address).netloc or "?" in address or "#" in address:
        return (
            "The address must not contain a user name, password, '?' or '#'. The "
            "launcher can only download public files, without a sign-in."
        )
    return None


def find_package_problem(fields: Mapping[str, Any]) -> str | None:
    """Return what makes a merged package incomplete or contradictory, if anything.

    Args:
        fields: Fields of the package, merged from the definition files to check
            and checked by `load_definition_file()`.

    Returns:
        What is wrong, as a message for the user, or None if the package is
        complete.
    """
    if "distribution" not in fields:
        return (
            "Add the field 'distribution' with the name of the package to install. "
            "If you want to change a package that another file defines, check the "
            "spelling of the package ID."
        )
    if "source" not in fields:
        return "Add the field 'source' with the value 'pypi' or 'git'."
    if fields["source"] == Source.GIT:
        if "url" not in fields:
            return "A git source needs the field 'url' with the repository address."
        if "tag" in fields and "version" in fields:
            return (
                "A git source installs either the release tag in 'tag', or the "
                "newest release tag that 'version' allows. Remove one of the two "
                "fields."
            )
    else:
        present = [key for key in ("url", "tag") if key in fields]
        if present:
            names = " and ".join(repr(key) for key in present)
            return f"A PyPI source has no repository, so it cannot have {names}."
    applications = fields.get("applications", {})
    if not applications:
        return (
            "Add at least one application, in a table "
            "[packages.<package ID>.applications.<application ID>]."
        )
    for application_id, application in applications.items():
        if "name" not in application:
            return (
                f"The application {application_id!r} has no field 'name'. "
                "Add the name to show in the launcher."
            )
    return None


def _build_application(
    application_id: str, fields: Mapping[str, Any]
) -> ApplicationDefinition:
    icon = fields.get("icon")
    if icon is not None and _is_bare_name(icon):
        icon = None
    icon_dark = fields.get("icon_dark")
    return ApplicationDefinition(
        id=application_id,
        name=fields["name"],
        entry_point=fields.get("entry_point"),
        description=fields.get("description"),
        visible=fields.get("visible", True),
        documentation=fields.get("documentation"),
        icon=icon or icon_dark,
        icon_dark=icon_dark or icon,
    )


def _check_top_level(data: dict[str, Any], path: Path, level: Level) -> None:
    known = {"packages"}
    if level == Level.DEFAULT:
        known.add("cooldowns")
    elif "cooldowns" in data:
        _raise_invalid(
            path,
            "At the top level",
            "the table 'cooldowns' is not allowed in your own definition files. "
            "Remove it, and set the release cooldown of a package in the settings of "
            'the launcher instead, on the page "Release cooldown".',
        )
    _check_known_keys(data, known, path, "At the top level")


def _check_cooldowns(data: dict[str, Any], path: Path) -> dict[str, int]:
    table = data.get("cooldowns", {})
    if not isinstance(table, dict):
        _raise_invalid(path, "At the top level", "'cooldowns' must be a table.")
    location = "In the table 'cooldowns'"
    cooldowns: dict[str, int] = {}
    for name, days in table.items():
        if (problem := _check_distribution(name)) is not None:
            _raise_invalid(path, location, f"each name {problem}")
        if not is_valid_cooldown(days):
            _raise_invalid(
                path,
                location,
                f"the cooldown of the package {name!r} must be a whole number of "
                f"days from 0 to {MAXIMUM_COOLDOWN}, such as 7, not {days!r}.",
            )
        canonical_name = canonicalize_name(name)
        if canonical_name in cooldowns:
            _raise_invalid(
                path,
                location,
                f"the package {canonical_name!r} is set twice, in different "
                "spellings. Keep only one of them.",
            )
        cooldowns[canonical_name] = days
    return cooldowns


def _check_packages(data: dict[str, Any], path: Path) -> dict[str, dict[str, Any]]:
    packages = data.get("packages", {})
    if not isinstance(packages, dict):
        _raise_invalid(path, "At the top level", "'packages' must be a table.")

    for package_id, package in packages.items():
        location = f"In the package {package_id!r}"
        if not isinstance(package, dict):
            _raise_invalid(path, location, "the package must be a table.")
        _check_fields(package, _PACKAGE_CHECKS, {"applications"}, path, location)

        applications = package.get("applications", {})
        if not isinstance(applications, dict):
            _raise_invalid(path, location, "'applications' must be a table.")
        for application_id, application in applications.items():
            location = (
                f"In the application {application_id!r} of the package {package_id!r}"
            )
            if not isinstance(application, dict):
                _raise_invalid(path, location, "the application must be a table.")
            _check_fields(application, _APPLICATION_CHECKS, set(), path, location)
    return packages


def _check_fields(
    table: dict[str, Any],
    checks: Mapping[str, Callable[[Any], str | None]],
    other_keys: set[str],
    path: Path,
    location: str,
) -> None:
    _check_known_keys(table, set(checks) | other_keys, path, location)
    for key, value in table.items():
        if key in checks and (problem := checks[key](value)) is not None:
            _raise_invalid(path, location, f"the field {key!r} {problem}")


def _check_known_keys(
    table: dict[str, Any], known: set[str], path: Path, location: str
) -> None:
    for key in table:
        if key not in known:
            allowed = ", ".join(repr(name) for name in sorted(known))
            _raise_invalid(
                path,
                location,
                f"the field {key!r} is unknown. Check its spelling. "
                f"Allowed fields: {allowed}.",
            )


def _raise_invalid(path: Path, location: str, detail: str) -> NoReturn:
    raise DefinitionError(
        f"The definition file '{path}' is invalid. {location}, {detail}",
        paths=[path],
    )


_BARE_NAME_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _check_distribution(value: Any) -> str | None:
    if not is_valid_name(value):
        return (
            f"must be a package name, such as 'rawtrace-qc', not {value!r}. "
            "Use only letters, digits, '.', '_' and '-', and start and end with a "
            "letter or digit."
        )
    return None


def _check_source(value: Any) -> str | None:
    if value not in Source:
        return f"must be 'pypi' or 'git', not {value!r}."
    return None


def _check_git_url(value: Any) -> str | None:
    if not is_url(value, {"https", "ssh"}):
        return (
            "must be the address of a git repository that starts with 'https://' "
            f"or 'ssh://', not {value!r}."
        )
    parts = urlsplit(value)
    if parts.password is not None or (parts.scheme == "https" and parts.username):
        return (
            "must not contain a user name, password or access token. Remove them "
            "from the address. For a private repository, Git uses the sign-in "
            "stored on this computer, for example by Git Credential Manager."
        )
    if parts.query or parts.fragment:
        return (
            f"must be the address of the repository without '?' or '#', not {value!r}."
        )
    if parts.scheme == "ssh" and not has_valid_port(value):
        host, _, path_start = parts.netloc.rpartition(":")
        if path_start.isdecimal():
            return f"must have a port number from 0 to 65535, not {value!r}."
        return (
            "must have '/' and not ':' before the path: write "
            f"{f'ssh://{host}/{path_start}{parts.path}'!r}, not {value!r}."
        )
    return None


def _check_tag(value: Any) -> str | None:
    if not isinstance(value, str) or not value or "#" in value or _has_space(value):
        return (
            f"must be a release tag without spaces or '#', such as 'v1.2.0', not "
            f"{value!r}."
        )
    return None


def _check_extras(value: Any) -> str | None:
    if not isinstance(value, list) or not all(is_valid_name(e) for e in value):
        return (
            f'must be a list of extra names, such as ["gui"], not {value!r}. '
            "Use only letters, digits, '.', '_' and '-' in the names, and start "
            "and end them with a letter or digit."
        )
    return None


def _check_version(value: Any) -> str | None:
    problem = (
        f"must be a version constraint, such as '>=0.3, <0.4', not {value!r}. "
        "For exactly one version, write '==0.3'. Leave the field out to allow "
        "every version."
    )
    if not isinstance(value, str) or not value.strip():
        return problem
    try:
        SpecifierSet(value)
    except InvalidSpecifier:
        return problem
    return None


def _check_entry_point(value: Any) -> str | None:
    if not _is_bare_name(value):
        return (
            f"must be the bare name of a program, such as 'rawtrace-qc-gui', not "
            f"{value!r}. Use only letters, digits, '.', '_' and '-', without a "
            "folder, spaces or arguments."
        )
    if value.lower().endswith(".exe"):
        return (
            "must be the name of the program without '.exe': write "
            f"{value[:-4]!r}, not {value!r}."
        )
    return None


def _check_icon(value: Any) -> str | None:
    # Released launchers accept only a name, so lists of tools still have one.
    return None if _is_bare_name(value) else _check_icon_address(value)


def _check_icon_address(value: Any) -> str | None:
    if not isinstance(value, str):
        return f"must be the web address of a PNG picture, not {value!r}."
    if (problem := find_address_problem(value)) is not None:
        return f"must be the web address of a PNG picture. {problem}"
    return None


def _check_name(value: Any) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return f"must be a text and must not be empty, not {value!r}."
    return None


def _check_description(value: Any) -> str | None:
    if not isinstance(value, str):
        return f"must be a text, not {value!r}."
    return None


def _check_visible(value: Any) -> str | None:
    if not isinstance(value, bool):
        return f"must be true or false, not {value!r}."
    return None


def _check_documentation(value: Any) -> str | None:
    if not is_url(value, {"http", "https"}):
        return (
            "must be a web address that starts with 'https://' or 'http://', "
            f"not {value!r}."
        )
    return None


def _is_bare_name(value: Any) -> bool:
    return isinstance(value, str) and _BARE_NAME_PATTERN.fullmatch(value) is not None


def _has_space(value: str) -> bool:
    return any(character.isspace() for character in value)


_PACKAGE_CHECKS: dict[str, Callable[[Any], str | None]] = {
    "distribution": _check_distribution,
    "source": _check_source,
    "url": _check_git_url,
    "tag": _check_tag,
    "extras": _check_extras,
    "version": _check_version,
}

_APPLICATION_CHECKS: dict[str, Callable[[Any], str | None]] = {
    "entry_point": _check_entry_point,
    "name": _check_name,
    "description": _check_description,
    "visible": _check_visible,
    "documentation": _check_documentation,
    "icon": _check_icon,
    "icon_dark": _check_icon_address,
}
