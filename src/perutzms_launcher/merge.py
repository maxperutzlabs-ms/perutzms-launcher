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
as written. So are two packages that install the same distribution. A package
with a conflict or an incomplete definition is left out of the configuration, and
the problem is reported, so that the other packages can still be used.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from itertools import groupby
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name

from perutzms_launcher.definitions import (
    DefinitionFile,
    Level,
    PackageDefinition,
    build_package,
    canonical_extras,
)
from perutzms_launcher.errors import DefinitionError


@dataclass(frozen=True)
class Configuration:
    """Resolved configuration: the packages that can be used, and the problems.

    Attributes:
        packages: Complete package definitions, keyed by package ID.
        problems: Problems that left a package or a definition file out of the
            configuration, with a message for the user.
    """

    packages: Mapping[str, PackageDefinition]
    problems: tuple[DefinitionError, ...]


def merge_definitions(files: Iterable[DefinitionFile]) -> Configuration:
    """Merge definition files by priority level into the resolved configuration.

    Packages appear in the order in which the files define them, with the files of
    lower levels first.

    Args:
        files: Loaded definition files. Files of the same level may come in any
            order.

    Returns:
        The packages that are complete and free of conflicts, and one problem for
        each conflicting field, each incomplete package and each set of packages
        that install the same distribution.
    """
    files = sorted(files, key=lambda file: file.level)
    contributions: dict[str, list[DefinitionFile]] = defaultdict(list)
    for file in files:
        for package_id in file.packages:
            contributions[package_id].append(file)

    packages: dict[str, PackageDefinition] = {}
    problems: list[DefinitionError] = []
    for package_id, package_files in contributions.items():
        conflicts = list(_find_conflicts(package_id, package_files))
        if conflicts:
            problems.extend(conflicts)
            continue
        fields: dict[str, Any] = {}
        for _, level_files in groupby(package_files, key=lambda file: file.level):
            override: dict[str, Any] = {}
            for file in level_files:
                override = _merge_tables(override, file.packages[package_id])
            for field, replaced in (("tag", "version"), ("version", "tag")):
                if field in override:
                    fields.pop(replaced, None)
            fields = _merge_tables(fields, override)
        try:
            packages[package_id] = build_package(package_id, fields, package_files)
        except DefinitionError as error:
            problems.append(error)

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


def _find_conflicts(
    package_id: str, files: list[DefinitionFile]
) -> Iterator[DefinitionError]:
    files_by_value: dict[
        tuple[Level, tuple[str, ...]], dict[Any, list[DefinitionFile]]
    ] = defaultdict(lambda: defaultdict(list))
    for file in files:
        for field, value in _leaves(file.packages[package_id]):
            files_by_value[file.level, field][_comparable(field, value)].append(file)
    for (_, field), by_value in files_by_value.items():
        if len(by_value) > 1:
            yield _field_conflict(package_id, field, sum(by_value.values(), []))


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


def _field_conflict(
    package_id: str, field: tuple[str, ...], files: list[DefinitionFile]
) -> DefinitionError:
    if field[0] == "applications":
        _, application_id, key = field
        name = f"the field {key!r} of its application {application_id!r}"
    else:
        name = f"the field {field[0]!r}"
    names = ", ".join(file.display_name for file in files)
    return DefinitionError(
        f"The package {package_id!r} cannot be used, because the definition files "
        f"{names} set {name} to different values. Set the field in only one of "
        "these files, or set it to the same value in all of them.",
        paths=[file.path for file in files],
    )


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
