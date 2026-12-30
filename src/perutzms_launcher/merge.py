"""Merging of definition files into the resolved configuration.

Files are applied in the order of their priority level, so that a higher level
overrides a lower one:

- A value that is not a table (text, true or false, or an array) replaces the
  value of a lower level.
- Tables merge key by key, so applications merge by ID inside their package.
- A field that a file does not set keeps the value of the lower level.
- A level that sets `tag` or `version` drops the other one of the two from lower
  levels, since a git source cannot have both.

Two files at the same level that set the same field of a package to different values
are a conflict. Version constraints and extras are compared by their meaning, not
as written. If a level has a conflict for a package, or makes it incomplete or
contradictory, the package is used without that level and the levels above it,
and the problem is reported. The complete result counts: a level that is
incomplete on its own is fine if a level above completes it. A package without a
usable level is left out, and so are two packages that install the same
distribution, so that the other packages can still be used.

Release cooldowns are not merged, since only the default configuration can set them.

`describe_changes()` compares two versions of the default configuration field by
field, with the same comparison by meaning.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from difflib import get_close_matches
from enum import StrEnum
from itertools import chain, groupby
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from perutzms_launcher.cooldown import combine_cooldowns
from perutzms_launcher.definitions import (
    DefinitionFile,
    PackageDefinition,
    Source,
    build_package,
    canonical_extras,
    find_package_problem,
)
from perutzms_launcher.errors import DefinitionError


@dataclass(frozen=True)
class Configuration:
    """Resolved configuration: usable packages, release cooldowns and problems.

    Attributes:
        packages: Complete package definitions, keyed by package ID.
        problems: Problems with the definition files, with a message for the
            user: packages or files left out, and settings not applied.
        cooldowns: Release cooldowns in days from the default configuration, keyed
            by canonical name of the PyPI package. A name does not have to belong
            to one of the packages.
    """

    packages: Mapping[str, PackageDefinition]
    problems: tuple[DefinitionError, ...]
    cooldowns: Mapping[str, int]


class ChangeKind(StrEnum):
    """What happens to a tool in a new default configuration."""

    NEW = "new"
    CHANGED = "changed"
    REMOVED = "removed"


@dataclass(frozen=True)
class ToolChange:
    """One change of a tool in a new default configuration.

    Attributes:
        tool: Names of the applications that change, on one line. A renamed one
            has its old name, which the user knows. If only the release cooldown of
            another package changes, the name of that package.
        package: ID of the package that the tool belongs to, or the name of the
            other package.
        kind: What happens to the tool. A changed tool can have several changes.
        text: What changes, for the user. Values from the file are quoted, so that
            they cannot add lines.
    """

    tool: str
    package: str
    kind: ChangeKind
    text: str

    @property
    def sentence(self) -> str:
        """The change with the names of the tool and the package, for the log."""
        return f"{self.tool} (package {self.package!r}), {self.kind}: {self.text}"


@dataclass(frozen=True)
class ConfigurationChanges:
    """Changes between the default configuration in use and a new one.

    Attributes:
        needs_confirmation: Whether the user must accept the new configuration
            before it applies, because it changes what is installed or started.
        tools: The changes, one per new or removed package or application, one
            per changed field and one per changed release cooldown. If any change
            needs a confirmation, only those changes are included. Empty if
            nothing changed.
    """

    needs_confirmation: bool
    tools: tuple[ToolChange, ...]


_Conflict = tuple[tuple[str, ...], list[DefinitionFile]]

_FIELDS_WITHOUT_CONFIRMATION = frozenset(
    {"name", "description", "icon", "icon_dark", "documentation", "visible"}
)

_FIELD_TEXT = {
    "distribution": "Package",
    "source": "Source",
    "url": "Git repository",
    "tag": "Git tag",
    "extras": "Extras",
    "version": "Allowed versions",
    "name": "Name",
    "description": "Description",
    "icon": "Icon",
    "icon_dark": "Icon for the dark mode",
    "documentation": "Documentation",
    "entry_point": "Program",
    "visible": "Shown in the strip",
}


def merge_definitions(files: Iterable[DefinitionFile]) -> Configuration:
    """Merge definition files by priority level into the resolved configuration.

    Packages appear in the order in which the files define them, with the files of
    lower levels first.

    Args:
        files: Loaded definition files. Files of the same level may come in any
            order.

    Returns:
        The packages that are complete and free of conflicts, and the problems:
        one for each package used without some levels, naming their settings; one
        for each conflicting field or incomplete package that is left out; and one
        for each set of packages that install the same distribution. The release
        cooldowns are those of the default configuration.
    """
    files = sorted(files, key=lambda file: file.level)
    contributions: dict[str, list[DefinitionFile]] = defaultdict(list)
    for file in files:
        for package_id in file.packages:
            contributions[package_id].append(file)

    packages: dict[str, PackageDefinition] = {}
    problems: list[DefinitionError] = []
    for package_id, package_files in contributions.items():
        levels = [
            list(level_files)
            for _, level_files in groupby(package_files, key=lambda file: file.level)
        ]
        conflicts = [_find_conflicts(package_id, level_files) for level_files in levels]
        kept = _count_usable_levels(package_id, levels, conflicts)
        if kept == 0:
            level_conflicts = [
                _conflict_error(package_id, field, conflict_files)
                for level_conflicts in conflicts
                for field, conflict_files in level_conflicts
            ]
            if level_conflicts:
                problems.extend(level_conflicts)
                continue
            kept = len(levels)
        fields = _merge_levels(package_id, levels[:kept])
        if "distribution" not in fields:
            similar_id = _find_similar_id(package_id, contributions)
            if similar_id is not None:
                problems.append(
                    _misspelled_id_error(package_id, similar_id, package_files)
                )
                continue
        try:
            packages[package_id] = build_package(
                package_id, fields, chain.from_iterable(levels[:kept])
            )
        except DefinitionError as error:
            problems.append(error)
            continue
        if kept < len(levels):
            dropped_conflicts = list(chain.from_iterable(conflicts[kept:]))
            if dropped_conflicts:
                reason = " ".join(
                    _describe_conflict(field, conflict_files)
                    for field, conflict_files in dropped_conflicts
                )
            else:
                reason = (
                    "Together with the other definition files, they make the "
                    "package incomplete or contradictory. "
                    f"{find_package_problem(_merge_levels(package_id, levels))}"
                )
            problems.append(
                _ignored_settings_error(
                    package_id, list(chain.from_iterable(levels[kept:])), reason
                )
            )

    by_distribution: dict[str, list[str]] = defaultdict(list)
    for package in packages.values():
        by_distribution[canonicalize_name(package.distribution)].append(package.id)
    for distribution, package_ids in by_distribution.items():
        if len(package_ids) > 1:
            problems.append(
                _distribution_conflict(distribution, package_ids, contributions)
            )
            for package_id in package_ids:
                del packages[package_id]

    return Configuration(
        packages=packages,
        problems=tuple(problems),
        cooldowns={
            name: days for file in files for name, days in file.cooldowns.items()
        },
    )


def describe_changes(
    in_use: DefinitionFile, new: DefinitionFile
) -> ConfigurationChanges:
    """Compare a new default configuration with the one in use, field by field.

    Fields are compared by meaning, so `">=0.3, <0.4"` and `"<0.4,>=0.3"` are
    equal, and so are extras in another order or spelling. The order of packages
    and applications is not compared. A change needs a confirmation unless it
    concerns only the application fields `name`, `description`, `icon`,
    `icon_dark`, `documentation` and `visible`. A new or removed application with
    a program to start needs one, too, and so does every change of a release
    cooldown.

    Args:
        in_use: The default configuration in use. Every package in it must be
            complete.
        new: The new default configuration. Every package in it must be
            complete.

    Returns:
        Whether a confirmation is needed, and the changes, for the user.
    """
    changes: list[tuple[bool, ToolChange]] = []
    for package_id in dict.fromkeys([*new.packages, *in_use.packages]):
        old_package = in_use.packages.get(package_id, {})
        new_package = new.packages.get(package_id, {})
        if package_id not in in_use.packages:
            change = ToolChange(
                _tool_names(new_package),
                package_id,
                ChangeKind.NEW,
                _describe_new_package(new_package),
            )
            changes.append((True, change))
        elif package_id not in new.packages:
            change = ToolChange(
                _tool_names(old_package),
                package_id,
                ChangeKind.REMOVED,
                "No longer in the list. If it is installed, it stays installed.",
            )
            changes.append((True, change))
        else:
            changes.extend(_compare_packages(package_id, old_package, new_package))
    changes.extend((True, change) for change in _compare_cooldowns(in_use, new))
    needs_confirmation = any(confirm for confirm, _ in changes)
    return ConfigurationChanges(
        needs_confirmation=needs_confirmation,
        tools=tuple(
            change for confirm, change in changes if confirm or not needs_confirmation
        ),
    )


def _compare_packages(
    package_id: str, old: Mapping[str, Any], new: Mapping[str, Any]
) -> Iterator[tuple[bool, ToolChange]]:
    """Yield the changes, each with whether it needs a confirmation."""
    old_applications = old["applications"]
    new_applications = new["applications"]
    for application_id in dict.fromkeys([*new_applications, *old_applications]):
        if application_id in old_applications and application_id in new_applications:
            continue
        added = application_id in new_applications
        application = (new_applications if added else old_applications)[application_id]
        distribution = _format_value(new["distribution"])
        yield (
            "entry_point" in application,
            ToolChange(
                _one_line(application["name"]),
                package_id,
                ChangeKind.NEW if added else ChangeKind.REMOVED,
                f"{_describe_program(application)} It belongs to the package "
                f"{distribution}."
                if added
                else "No longer in the list. Its package "
                f"{distribution} stays in the list.",
            ),
        )
    old_fields = dict(_leaves(old))
    new_fields = dict(_leaves(new))
    for field in dict.fromkeys([*old_fields, *new_fields]):
        in_application = field[0] == "applications"
        if in_application and (
            field[1] not in old_applications or field[1] not in new_applications
        ):
            continue
        old_value = old_fields.get(field)
        new_value = new_fields.get(field)
        if (
            old_value is not None
            and new_value is not None
            and _comparable(field, old_value) == _comparable(field, new_value)
        ):
            continue
        yield (
            _needs_confirmation(field),
            ToolChange(
                _one_line(old_applications[field[1]]["name"])
                if in_application
                else _tool_names(old),
                package_id,
                ChangeKind.CHANGED,
                _describe_field_change(field[-1], old_value, new_value),
            ),
        )


def _compare_cooldowns(
    in_use: DefinitionFile, new: DefinitionFile
) -> Iterator[ToolChange]:
    for name in dict.fromkeys([*new.cooldowns, *in_use.cooldowns]):
        old_days = in_use.cooldowns.get(name)
        new_days = new.cooldowns.get(name)
        if old_days == new_days:
            continue
        text = f"{_format_cooldown(name, new_days)} instead of " + _format_cooldown(
            name, old_days
        )
        if new_days == 0:
            text += "; new releases are installed without waiting"
        old_id = _find_package_id(name, in_use)
        new_id = _find_package_id(name, new)
        if new_id is not None and new_id in in_use.packages:
            package_id, package = new_id, in_use.packages[new_id]
            kind = ChangeKind.CHANGED
        elif new_id is not None:
            package_id, package = new_id, new.packages[new_id]
            kind = ChangeKind.NEW
        elif old_id is not None and old_id not in new.packages:
            package_id, package = old_id, in_use.packages[old_id]
            kind = ChangeKind.REMOVED
        else:
            yield ToolChange(
                name,
                name,
                ChangeKind.CHANGED,
                f"Release cooldown of this package: {text}",
            )
            continue
        yield ToolChange(
            _tool_names(package), package_id, kind, f"Release cooldown: {text}"
        )


def _find_package_id(name: str, file: DefinitionFile) -> str | None:
    """Return the ID of the package that installs a distribution."""
    return next(
        (
            package_id
            for package_id, package in file.packages.items()
            if canonicalize_name(package["distribution"]) == name
        ),
        None,
    )


def _needs_confirmation(field: tuple[str, ...]) -> bool:
    return field[0] != "applications" or field[-1] not in _FIELDS_WITHOUT_CONFIRMATION


def _tool_names(package: Mapping[str, Any]) -> str:
    return ", ".join(
        _one_line(application["name"])
        for application in package["applications"].values()
    )


def _one_line(name: str) -> str:
    return " ".join(name.split())


def _describe_new_package(package: Mapping[str, Any]) -> str:
    installs = f"Installs {_format_value(package['distribution'])}"
    if extras := package.get("extras"):
        installs += f" with the extras {_format_value(extras)}"
    version = package.get("version")
    if package["source"] == Source.GIT:
        installs += f" from the git repository {_format_value(package['url'])}"
        if "tag" in package:
            installs += f" at the tag {_format_value(package['tag'])}"
        else:
            installs += " at the newest release tag"
            if version is not None:
                installs += f" that {_format_value(version)} allows"
    else:
        installs += " from PyPI"
        if version is not None:
            installs += f", in a version that {_format_value(version)} allows"
    applications = list(package["applications"].values())
    if len(applications) == 1:
        programs = [_describe_program(applications[0])]
    else:
        programs = [
            f"{_format_value(application['name'])}: {_describe_program(application)}"
            for application in applications
        ]
    return " ".join([f"{installs}.", *programs])


def _describe_program(application: Mapping[str, Any]) -> str:
    if "entry_point" in application:
        return f"Starts the program {_format_value(application['entry_point'])}."
    return "Has no program to start."


def _describe_field_change(field: str, old: Any, new: Any) -> str:
    name = _FIELD_TEXT[field]
    if old is None:
        return f"{name}: {_format_value(new)}, not set before"
    if new is None:
        return f"{name}: no longer set, {_format_value(old)} before"
    return f"{name}: {_format_value(new)} instead of {_format_value(old)}"


def _format_cooldown(name: str, days: int | None) -> str:
    if days is not None:
        return _format_days(days)
    default = combine_cooldowns(None, {}, {}).packages.get(name)
    if default is None:
        return "the general one"
    return f"the launcher's own default of {_format_days(default)}"


def _format_days(days: int) -> str:
    return "1 day" if days == 1 else f"{days} days"


def _format_value(value: Any) -> str:
    # JSON writes values as in a TOML file and escapes line breaks, so that a
    # value from a download cannot add lines to the confirmation dialog.
    return json.dumps(value, ensure_ascii=False)


def _count_usable_levels(
    package_id: str,
    levels: list[list[DefinitionFile]],
    conflicts: list[list[_Conflict]],
) -> int:
    for kept in range(len(levels), 0, -1):
        if any(conflicts[:kept]):
            continue
        if find_package_problem(_merge_levels(package_id, levels[:kept])) is None:
            return kept
    return 0


def _merge_levels(
    package_id: str, levels: list[list[DefinitionFile]]
) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for level_files in levels:
        override: dict[str, Any] = {}
        for file in level_files:
            override = _merge_tables(override, file.packages[package_id])
        for field, replaced in (("tag", "version"), ("version", "tag")):
            if field in override:
                fields.pop(replaced, None)
        fields = _merge_tables(fields, override)
    return fields


def _find_conflicts(package_id: str, files: list[DefinitionFile]) -> list[_Conflict]:
    files_by_value: dict[tuple[str, ...], dict[Any, list[DefinitionFile]]] = (
        defaultdict(lambda: defaultdict(list))
    )
    for file in files:
        for field, value in _leaves(file.packages[package_id]):
            files_by_value[field][_comparable(field, value)].append(file)
    return [
        (field, sum(by_value.values(), []))
        for field, by_value in files_by_value.items()
        if len(by_value) > 1
    ]


def _leaves(
    table: Mapping[str, Any], prefix: tuple[str, ...] = ()
) -> Iterator[tuple[tuple[str, ...], Any]]:
    for key, value in table.items():
        if isinstance(value, dict):
            yield from _leaves(value, (*prefix, key))
        else:
            yield (*prefix, key), value


def _comparable(field: tuple[str, ...], value: Any) -> Any:
    if field == ("version",):
        return SpecifierSet(value)
    if field == ("extras",):
        return canonical_extras(value)
    return value


def _merge_tables(
    base: Mapping[str, Any], override: Mapping[str, Any]
) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_tables(merged[key], value)
        else:
            merged[key] = value
    return merged


def _find_similar_id(
    package_id: str, contributions: Mapping[str, list[DefinitionFile]]
) -> str | None:
    ids_by_name: dict[str, str] = {
        canonicalize_name(other_id): other_id
        for other_id, files in contributions.items()
        if any("distribution" in file.packages[other_id] for file in files)
    }
    matches = get_close_matches(
        canonicalize_name(package_id), ids_by_name, n=1, cutoff=0.8
    )
    return ids_by_name[matches[0]] if matches else None


def _misspelled_id_error(
    package_id: str, similar_id: str, files: list[DefinitionFile]
) -> DefinitionError:
    names = ", ".join(file.display_name for file in files)
    return DefinitionError(
        f"The settings for the package {package_id!r} are not applied (definition "
        f"files: {names}), because no other file defines a package with this ID. "
        f"Did you mean {similar_id!r}? Then correct the package ID. If it is a new "
        "package, add the field 'distribution' with the name of the package to "
        "install.",
        paths=[file.path for file in files],
    )


def _conflict_error(
    package_id: str, field: tuple[str, ...], files: list[DefinitionFile]
) -> DefinitionError:
    return DefinitionError(
        f"The package {package_id!r} cannot be used. "
        f"{_describe_conflict(field, files)}",
        paths=[file.path for file in files],
    )


def _ignored_settings_error(
    package_id: str,
    files: list[DefinitionFile],
    reason: str,
) -> DefinitionError:
    parts = []
    for file in files:
        fields = [_field_name(field) for field, _ in _leaves(file.packages[package_id])]
        parts.append(
            f"{file.display_name} ({', '.join(fields)})"
            if fields
            else file.display_name
        )
    settings = ", ".join(parts)
    return DefinitionError(
        f"The settings for the package {package_id!r} in {settings} are not "
        f"applied. {reason} The package is used without these settings until you "
        "change them.",
        paths=[file.path for file in files],
    )


def _describe_conflict(field: tuple[str, ...], files: list[DefinitionFile]) -> str:
    names = ", ".join(file.display_name for file in files)
    return (
        f"The definition files {names} set the field {_field_name(field)} to "
        "different values. Set the field in only one of these files, or set it to "
        "the same value in all of them."
    )


def _field_name(field: tuple[str, ...]) -> str:
    if field[0] == "applications":
        _, application_id, key = field
        return f"{key!r} of the application {application_id!r}"
    return repr(field[0])


def _distribution_conflict(
    distribution: str,
    package_ids: list[str],
    contributions: Mapping[str, list[DefinitionFile]],
) -> DefinitionError:
    files = {
        file.path: file
        for package_id in package_ids
        for file in contributions[package_id]
    }.values()
    ids = ", ".join(repr(package_id) for package_id in package_ids)
    names = ", ".join(file.display_name for file in files)
    return DefinitionError(
        f"The packages {ids} cannot be used, because they all install the package "
        f"{distribution!r} (definition files: {names}). A package can be installed "
        "only once. Use the same package ID in all files to change a package, or "
        "remove the extra packages.",
        paths=[file.path for file in files],
    )
