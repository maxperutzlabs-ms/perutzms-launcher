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
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import chain, groupby
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from perutzms_launcher.definitions import (
    DefinitionFile,
    PackageDefinition,
    build_package,
    canonical_extras,
    find_package_problem,
)
from perutzms_launcher.errors import DefinitionError


@dataclass(frozen=True)
class Configuration:
    """Resolved configuration: the packages that can be used, and the problems.

    Attributes:
        packages: Complete package definitions, keyed by package ID.
        problems: Problems with the definition files, with a message for the
            user: packages or files left out, and settings not applied.
    """

    packages: Mapping[str, PackageDefinition]
    problems: tuple[DefinitionError, ...]


_Conflict = tuple[tuple[str, ...], list[DefinitionFile]]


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
        for each set of packages that install the same distribution.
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
        try:
            packages[package_id] = build_package(
                package_id,
                _merge_levels(package_id, levels[:kept]),
                chain.from_iterable(levels[:kept]),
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

    return Configuration(packages=packages, problems=tuple(problems))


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
    fields_by_file = [
        (file, [_field_name(field) for field, _ in _leaves(file.packages[package_id])])
        for file in files
    ]
    fields_by_file = [(file, fields) for file, fields in fields_by_file if fields]
    settings = ", ".join(
        f"{file.display_name} ({', '.join(fields)})" for file, fields in fields_by_file
    )
    return DefinitionError(
        f"The settings for the package {package_id!r} in {settings} are not "
        f"applied. {reason} The package is used without these settings until you "
        "change them.",
        paths=[file.path for file, _ in fields_by_file],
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
