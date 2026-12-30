"""The release cooldown: how old a release must be before the launcher installs it.

A cooldown is a number of whole days up to `MAXIMUM_COOLDOWN`, and 0 means no
cooldown. The general cooldown applies to every PyPI package that has no cooldown of
its own. A cooldown of a package applies wherever the package is installed, also as a
dependency of a tool.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION

DEFAULT_COOLDOWN = 7
"""The general cooldown in days, unless the user sets another one."""

MAXIMUM_COOLDOWN = 99
"""The longest cooldown in days, in general and for a single package."""

_LAUNCHER_COOLDOWNS = {DISTRIBUTION: 1}


@dataclass(frozen=True)
class Cooldowns:
    """The cooldowns that apply to an operation of `uv`.

    Attributes:
        general: The general cooldown in days, or None if it is not set, so that
            `uv` uses its own settings.
        packages: The cooldowns of single packages in days, keyed by canonical
            package name.
    """

    general: int | None
    packages: Mapping[str, int]

    def arguments(self) -> list[str]:
        """Return the arguments that pass the cooldowns to `uv`."""
        arguments = []
        if self.general is not None:
            arguments += ["--exclude-newer", _uv_value(self.general)]
        for name, days in self.packages.items():
            arguments += ["--exclude-newer-package", f"{name}={_uv_value(days)}"]
        return arguments


@dataclass(frozen=True)
class PackageCooldown:
    """The cooldown of a single package, and where it comes from.

    Attributes:
        name: Canonical name of the package.
        days: The cooldown in days.
        default: The default in days, from the list of tools or the launcher, or
            None if the package has none.
        chosen: Whether the user has set the cooldown.
    """

    name: str
    days: int
    default: int | None
    chosen: bool


def combine_cooldowns(
    general: int | None, listed: Mapping[str, int], chosen: Mapping[str, int]
) -> Cooldowns:
    """Combine the cooldowns from the launcher, the list of tools and the user.

    For each package, the user's cooldown goes before that of the list of tools,
    which goes before the launcher's own default. Package names are compared by
    their canonical form.

    Args:
        general: The general cooldown in days, or None if it is not set.
        listed: The cooldowns in days from the list of tools, keyed by package
            name.
        chosen: The cooldowns in days from the user's settings, keyed by package
            name.

    Returns:
        The cooldowns to use.
    """
    packages: dict[str, int] = {
        canonicalize_name(name): days
        for source in (_LAUNCHER_COOLDOWNS, listed, chosen)
        for name, days in source.items()
    }
    return Cooldowns(general=general, packages=packages)


def list_package_cooldowns(
    listed: Mapping[str, int], chosen: Mapping[str, int]
) -> tuple[PackageCooldown, ...]:
    """Return the cooldowns of single packages with their origin, sorted by name.

    Args:
        listed: The cooldowns in days from the list of tools, keyed by package
            name.
        chosen: The cooldowns in days from the user's settings, keyed by
            canonical package name.

    Returns:
        Every package with a cooldown of its own.
    """
    defaults = combine_cooldowns(None, listed, {}).packages
    return tuple(
        PackageCooldown(name, days, defaults.get(name), name in chosen)
        for name, days in sorted(
            combine_cooldowns(None, listed, chosen).packages.items()
        )
    )


def choose_package_cooldown(
    listed: Mapping[str, int], chosen: Mapping[str, int], name: str, days: int
) -> dict[str, int]:
    """Set the user's cooldown of a package.

    The default of the package is not kept as the user's own, so that the package
    follows a later change of the default.

    Args:
        listed: The cooldowns in days from the list of tools, keyed by package
            name.
        chosen: The cooldowns in days from the user's settings, keyed by
            canonical package name.
        name: Name of the package.
        days: The new cooldown in days.

    Returns:
        The new cooldowns for the user's settings.
    """
    name = canonicalize_name(name)
    changed = {**chosen, name: days}
    if combine_cooldowns(None, listed, {}).packages.get(name) == days:
        del changed[name]
    return changed


def is_valid_cooldown(value: Any) -> bool:
    """Return whether a value is a whole number of days from 0 to `MAXIMUM_COOLDOWN`."""
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and 0 <= value <= MAXIMUM_COOLDOWN
    )


def _uv_value(days: int) -> str:
    return f"{days} days" if days else "false"
