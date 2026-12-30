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


@dataclass(frozen=True)
class ConfigurationChanges:
    """Changes between the default configuration in use and a new one.

    Attributes:
        needs_confirmation: Whether the user must accept the new configuration
            before it applies, because it changes what is installed or started.
        descriptions: The changes as sentences for the user, one per new or
            removed package, one per changed field and one per changed release
            cooldown. If any change needs a confirmation, only those changes are
            described. Empty if nothing changed.
    """

    needs_confirmation: bool
    descriptions: tuple[str, ...]


_Conflict = tuple[tuple[str, ...], list[DefinitionFile]]

_FIELDS_WITHOUT_CONFIRMATION = frozenset(
    {"name", "description", "icon", "documentation", "visible"}
)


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
    `documentation` and `visible`. A new or removed application with a program
    to start needs one, too, and so does every change of a release cooldown.

    Args:
        in_use: The default configuration in use. Every package in it must be
            complete.
        new: The new default configuration. Every package in it must be
            complete.

    Returns:
        Whether a confirmation is needed, and the changes as text for the user.
    """
    changes: list[tuple[bool, str]] = []
    for package_id in dict.fromkeys([*new.packages, *in_use.packages]):
        old_package = in_use.packages.get(package_id, {})
        new_package = new.packages.get(package_id, {})
        old_fields = dict(_leaves(old_package))
        new_fields = dict(_leaves(new_package))
        changed = [
            field
            for field in dict.fromkeys([*old_fields, *new_fields])
            if field not in old_fields
            or field not in new_fields
            or _comparable(field, old_fields[field])
            != _comparable(field, new_fields[field])
        ]
        if not changed:
            continue
        if package_id not in in_use.packages:
            changes.append((True, _describe_new_package(package_id, new_package)))
            continue
        if package_id not in new.packages:
            changes.append(
                (
                    True,
                    "The new list of tools no longer contains "
                    f"{_package_label(package_id, old_package)}. If it is installed, "
                    "it stays installed.",
                )
            )
            continue
        label = _package_label(package_id, new_package)
        old_applications = old_package.get("applications", {})
        new_applications = new_package.get("applications", {})
        described: set[str] = set()
        for field in changed:
            if field[0] == "applications" and (
                field[1] not in old_applications or field[1] not in new_applications
            ):
                if field[1] not in described:
                    described.add(field[1])
                    changes.append(
                        _describe_application_change(
                            label,
                            old_applications.get(field[1]),
                            new_applications.get(field[1]),
                        )
                    )
                continue
            changes.append(
                (
                    _needs_confirmation(field),
                    _describe_field_change(
                        label, field, old_fields.get(field), new_fields.get(field)
                    ),
                )
            )
    changes.extend(
        (True, _describe_cooldown_change(name, old_days, new_days))
        for name in dict.fromkeys([*new.cooldowns, *in_use.cooldowns])
        if (old_days := in_use.cooldowns.get(name))
        != (new_days := new.cooldowns.get(name))
    )
    needs_confirmation = any(confirm for confirm, _ in changes)
    return ConfigurationChanges(
        needs_confirmation=needs_confirmation,
        descriptions=tuple(
            text for confirm, text in changes if confirm or not needs_confirmation
        ),
    )


def _needs_confirmation(field: tuple[str, ...]) -> bool:
    return field[0] != "applications" or field[-1] not in _FIELDS_WITHOUT_CONFIRMATION


def _package_label(package_id: str, package: Mapping[str, Any]) -> str:
    names = [application["name"] for application in package["applications"].values()]
    return f"{', '.join(names)} (package {package_id!r})"


def _describe_new_package(package_id: str, package: Mapping[str, Any]) -> str:
    installs = f"It installs {_format_value(package['distribution'])}"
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
    return " ".join(
        [
            f"{_package_label(package_id, package)} is new.",
            f"{installs}.",
            *map(_describe_application, package["applications"].values()),
        ]
    )


def _describe_application_change(
    label: str,
    old: Mapping[str, Any] | None,
    new: Mapping[str, Any] | None,
) -> tuple[bool, str]:
    if new is not None:
        return (
            "entry_point" in new,
            f"{label}: the application {_format_value(new['name'])} is new. "
            f"{_describe_application(new)}",
        )
    assert old is not None
    return (
        "entry_point" in old,
        f"{label}: the application {_format_value(old['name'])} is removed.",
    )


def _describe_application(application: Mapping[str, Any]) -> str:
    name = _format_value(application["name"])
    if "entry_point" in application:
        return f"{name} starts the program {_format_value(application['entry_point'])}."
    return f"{name} has no program to start."


def _describe_field_change(
    label: str, field: tuple[str, ...], old: Any, new: Any
) -> str:
    name = _field_name(field)
    if old is None:
        return f"{label}: {name} is set to {_format_value(new)}."
    if new is None:
        return f"{label}: {name} is removed; it was {_format_value(old)}."
    return f"{label}: {name} changes from {_format_value(old)} to {_format_value(new)}."


def _describe_cooldown_change(name: str, old: int | None, new: int | None) -> str:
    label = f"The release cooldown of the package {_format_value(name)}"
    if new is None:
        assert old is not None
        default = combine_cooldowns(None, {}, {}).packages.get(name)
        replacement = (
            "The general release cooldown"
            if default is None
            else f"The launcher's own default of {_format_days(default)}"
        )
        return (
            f"{label} is removed; it was {_format_days(old)}. {replacement} applies "
            "instead, unless you have set one for this package."
        )
    if old is None:
        change = f"is set to {_format_days(new)}"
    else:
        change = f"changes from {_format_days(old)} to {_format_days(new)}"
    if new == 0:
        effect = "New releases of it are installed without waiting"
    else:
        effect = (
            "Releases of it are installed only when they are at least "
            f"{_format_days(new)} old"
        )
    return (
        f"{label} {change}. {effect}, unless you have set another cooldown for this "
        "package."
    )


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
