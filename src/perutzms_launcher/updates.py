"""Finding updates of the launcher, the packages and the default configuration.

One check asks `uv tool list --outdated` once, for the launcher and every package
from a package index. For each newer version found, it asks `uv` whether a release
cooldown holds it back. Then it lists the tags of the git repository of every
package that follows release tags, and downloads the default configuration. A
failure fails only what it concerns: a failed list of outdated tools fails the
launcher and the packages from a package index, a failed question about a cooldown
or a failed git call only its package or the launcher, a failed download only the
default configuration. Failures are logged.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from packaging.utils import canonicalize_name
from packaging.version import Version

from perutzms_launcher import git
from perutzms_launcher.configuration import (
    DownloadedConfiguration,
    download_default_configuration,
)
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import (
    DefaultConfigurationError,
    LauncherError,
    UvError,
    UvNotFoundError,
    UvTimeoutError,
)
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    read_outdated_tools,
)
from perutzms_launcher.operations import is_held_back
from perutzms_launcher.reconcile import PackageState, PackageStatus
from perutzms_launcher.self_update import find_update

CHECK_INTERVAL = 24 * 60 * 60
"""Seconds between two checks for updates while the launcher runs."""


_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PackageUpdate:
    """A newer version of an installed package.

    Attributes:
        source: Source of the package.
        version: The newer version of a package from PyPI, or the newer release
            tag of a git package, as the repository lists it.
    """

    source: Source
    version: str

    def applies_to(self, tool: InstalledTool | None) -> bool:
        """Return whether the update is newer than an installed tool.

        So the result of a check stays valid across refreshes until the package
        is updated, by the launcher or by hand. An update from a package index
        no longer applies once the tool's version constraint excludes it.

        Args:
            tool: The installed tool of the package, or None if it is not
                installed.
        """
        if tool is None:
            return False
        requirement = tool.requirement
        if self.source == Source.GIT:
            return isinstance(requirement, GitRequirement) and git.is_newer_tag(
                self.version, requirement.revision
            )
        return replace(
            tool, latest=self.version
        ).upgrade_version is not None and Version(tool.version) < Version(self.version)


@dataclass(frozen=True)
class UpdateCheck:
    """The result of one check for updates.

    Attributes:
        updates: The packages with a newer version, keyed by package ID.
        failed: IDs of the packages whose check failed.
        launcher: The installed launcher if a newer version of it is available,
            as `self_update.find_update()` returns it, otherwise None.
        launcher_failed: Whether the check for a newer launcher failed.
        configuration: A new default configuration that is not accepted yet,
            otherwise None.
        configuration_failed: Whether downloading or accepting the default
            configuration failed.
    """

    updates: Mapping[str, PackageUpdate]
    failed: tuple[str, ...]
    launcher: InstalledTool | None
    launcher_failed: bool
    configuration: DownloadedConfiguration | None = None
    configuration_failed: bool = False


def check_for_updates(
    statuses: Iterable[PackageStatus],
    configuration_address: str,
    cooldowns: Cooldowns,
) -> UpdateCheck:
    """Find newer versions of the launcher, the packages and the default configuration.

    Only packages that are installed as configured are checked, from a package
    index or from git following release tags. A package from a package index has
    an update if the index has a newer version that the release cooldowns allow, both
    for the package and for what it needs: with a version constraint, only if that
    version satisfies it. If the index does not say when releases were published,
    the package fails. All this holds for the launcher, too. A git
    package has an update if its newest release tag that `version` allows is a
    newer version than the installed tag; a repository without such a tag fails
    the package. For a git package, the cooldowns are not checked, so installing
    this update can fail while a package it needs is held back.

    After a git repository did not answer in time, the remaining packages from
    the same host fail without asking git, so that a network that drops
    connections silently does not add a timeout per package.

    A new default configuration is only returned, also when `uv` is missing. The
    caller accepts it, at once if it needs no confirmation.

    Args:
        statuses: The configured packages with their state.
        configuration_address: The address of the default configuration in use.
        cooldowns: The release cooldowns.

    Returns:
        The updates found, and what failed.
    """
    try:
        outdated = read_outdated_tools(cooldowns)
    except (UvNotFoundError, UvError) as error:
        _logger.warning("The check for updates with uv failed: %s", error)
        outdated = None
    upgradable: dict[str, InstalledTool] = (
        {}
        if outdated is None
        else {
            canonicalize_name(tool.name): tool
            for tool in outdated.tools.values()
            if tool.upgrade_version is not None
        }
    )
    updates: dict[str, PackageUpdate] = {}
    failed: list[str] = []
    unanswered_hosts: set[str | None] = set()
    for status in statuses:
        package, tool = status.package, status.installed
        if status.state is not PackageState.INSTALLED or tool is None:
            continue
        if package.source == Source.PYPI:
            if outdated is None:
                failed.append(package.id)
            elif newer := upgradable.get(canonicalize_name(package.distribution)):
                try:
                    if not is_held_back(newer, cooldowns=cooldowns):
                        updates[package.id] = PackageUpdate(
                            Source.PYPI, str(newer.upgrade_version)
                        )
                except (UvNotFoundError, UvError) as error:
                    _log_failed_check(package.distribution, error)
                    failed.append(package.id)
            continue
        if not package.follows_tags or package.url is None:
            continue
        host = urlsplit(package.url).hostname
        if host in unanswered_hosts:
            _logger.warning(
                "%s was not checked for updates, because %s did not answer before",
                package.distribution,
                host,
            )
            failed.append(package.id)
            continue
        try:
            tag = _newer_tag(package, package.url, tool)
        except UvError as error:
            _log_failed_check(package.distribution, error)
            failed.append(package.id)
            if isinstance(error, UvTimeoutError):
                unanswered_hosts.add(host)
            continue
        if tag is not None:
            updates[package.id] = PackageUpdate(Source.GIT, tag)
    launcher = None if outdated is None else find_update(outdated)
    launcher_failed = outdated is None
    if launcher is not None:
        try:
            if is_held_back(launcher, cooldowns=cooldowns):
                launcher = None
        except (UvNotFoundError, UvError) as error:
            _log_failed_check(launcher.name, error)
            launcher, launcher_failed = None, True
    check = UpdateCheck(
        updates=updates,
        failed=tuple(failed),
        launcher=launcher,
        launcher_failed=launcher_failed,
    )
    try:
        download = download_default_configuration(configuration_address)
    except DefaultConfigurationError as error:
        _logger.warning("The check of the default configuration failed: %s", error)
        return replace(check, configuration_failed=True)
    return replace(check, configuration=download if download.is_new else None)


def _newer_tag(package: PackageDefinition, url: str, tool: InstalledTool) -> str | None:
    requirement = tool.requirement
    installed_tag = (
        requirement.revision if isinstance(requirement, GitRequirement) else None
    )
    tag = git.find_release_tag(url, package.version)
    return tag if git.is_newer_tag(tag, installed_tag) else None


def _log_failed_check(name: str, error: LauncherError) -> None:
    _logger.warning("%s could not be checked for updates: %s", name, error)
