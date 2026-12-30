"""Reconciliation of the resolved configuration with the installed tools."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit, urlunsplit

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION, git
from perutzms_launcher.definitions import PackageDefinition, Source, canonical_extras
from perutzms_launcher.installed import GitRequirement, InstalledTool, InstalledTools
from perutzms_launcher.merge import Configuration


class PackageState(StrEnum):
    """Installation state of a configured package."""

    NOT_INSTALLED = "not installed"
    INSTALLED = "installed"
    INSTALLATION_CHANGE = "installation change"
    """Installed, but from another source, or with other extras or another version
    constraint than configured. A reinstall applies the configuration."""
    BROKEN = "broken"
    """Installed, but damaged, so that `uv` cannot list the tool and it cannot be
    used. A reinstall repairs it."""


@dataclass(frozen=True)
class PackageStatus:
    """State of a configured package.

    Attributes:
        package: Definition of the package.
        state: Installation state of the package.
        installed: The installed tool of the package, or None if it is not
            installed or broken.
    """

    package: PackageDefinition
    state: PackageState
    installed: InstalledTool | None


@dataclass(frozen=True)
class Reconciliation:
    """State of every configured package, and the tools that no package installs.

    Attributes:
        packages: State of each package, keyed by package ID, in the order of the
            configuration.
        unreferenced: Installed tools that no package of the configuration
            installs, except the launcher itself.
        broken: Names of broken tools that no package of the configuration
            installs, except the launcher itself. A broken tool of a configured
            package gives the package the state broken instead.
    """

    packages: Mapping[str, PackageStatus]
    unreferenced: tuple[InstalledTool, ...]
    broken: tuple[str, ...]


def reconcile(
    configuration: Configuration, installed: InstalledTools
) -> Reconciliation:
    """Compare the configured packages with the installed tools.

    A package and a tool belong together when the tool's name is the package's
    distribution, compared as canonical package names. An installed package is an
    installation change when its source, extras or version constraint differs from
    the configuration. A git package without a `tag` is installed as configured
    when its installed revision is a release tag that its `version` allows. The
    Python that a tool runs on is not compared. A package whose tool is broken is
    not compared at all.

    Args:
        configuration: The resolved configuration.
        installed: The installed tools.

    Returns:
        The state of each configured package, and the unreferenced and broken
        tools.
    """
    tools: dict[str, InstalledTool] = {
        canonicalize_name(tool.name): tool for tool in installed.tools.values()
    }
    broken: dict[str, str] = {
        canonicalize_name(name): name for name in installed.broken
    }
    statuses: dict[str, PackageStatus] = {}
    for package_id, package in configuration.packages.items():
        name = canonicalize_name(package.distribution)
        is_broken = broken.pop(name, None) is not None
        tool = tools.pop(name, None)
        if tool is None:
            state = PackageState.BROKEN if is_broken else PackageState.NOT_INSTALLED
        elif _is_installed_as_configured(package, tool):
            state = PackageState.INSTALLED
        else:
            state = PackageState.INSTALLATION_CHANGE
        statuses[package_id] = PackageStatus(
            package=package, state=state, installed=tool
        )
    tools.pop(DISTRIBUTION, None)
    broken.pop(DISTRIBUTION, None)
    return Reconciliation(
        packages=statuses,
        unreferenced=tuple(tools.values()),
        broken=tuple(broken.values()),
    )


def _is_installed_as_configured(
    package: PackageDefinition, tool: InstalledTool
) -> bool:
    if canonical_extras(package.extras) != canonical_extras(tool.extras):
        return False
    if package.source == Source.GIT:
        if not isinstance(tool.requirement, GitRequirement) or _normalize_url(
            tool.requirement.url
        ) != _normalize_url(package.url):
            return False
        revision = tool.requirement.revision
        if package.tag is not None:
            return revision == package.tag
        return revision is not None and git.is_release_tag(revision, package.version)
    return tool.requirement == package.version


def _normalize_url(url: str | None) -> str | None:
    if url is None:
        return None
    parts = urlsplit(url)
    user, separator, host = parts.netloc.rpartition("@")
    return urlunsplit(parts._replace(netloc=user + separator + host.lower()))
