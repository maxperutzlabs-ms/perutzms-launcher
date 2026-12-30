"""The release cooldown: how old a release must be before the launcher installs it.

A cooldown is a number of whole days, and 0 means no cooldown. The general cooldown
applies to every PyPI package that has no cooldown of its own. A cooldown of a package
applies wherever the package is installed, also as a dependency of a tool.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION

DEFAULT_COOLDOWN = 7
"""The general cooldown in days, unless the user sets another one."""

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


def is_valid_cooldown(value: Any) -> bool:
    """Return whether a value is a cooldown: a whole number of days, 0 or more."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _uv_value(days: int) -> str:
    return f"{days} days" if days else "false"
