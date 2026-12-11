"""Finding updates of the launcher and the configured packages.

One check asks `uv tool list --outdated` once, for the launcher and every package
from a package index, then lists the tags of the git repository of every package
that follows release tags. A failure fails only the packages it concerns: a failed
`uv` call fails the launcher and the packages from a package index, a failed git
call only its package. Failures are logged.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from packaging.utils import canonicalize_name
from packaging.version import Version

from perutzms_launcher import git
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import UvError, UvNotFoundError, UvTimeoutError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    read_installed_tools,
)
from perutzms_launcher.reconcile import PackageState, PackageStatus
from perutzms_launcher.self_update import find_update

_VERB = "checked for updates"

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
    """

    updates: Mapping[str, PackageUpdate]
    failed: tuple[str, ...]
    launcher: InstalledTool | None
    launcher_failed: bool


def check_for_updates(statuses: Iterable[PackageStatus]) -> UpdateCheck:
    """Find newer versions of the launcher and of the given packages.

    Only packages that are installed as configured are checked, from a package
    index or from git following release tags. A package from a package index has
    an update if `uv tool upgrade` would install a newer version: with a version
    constraint, only if the newest version on the index satisfies it. A git
    package has an update if its newest release tag that `version` allows is a
    newer version than the installed tag; a repository without such a tag fails
    the package.

    After a git repository did not answer in time, the remaining packages from
    the same host fail without asking git, so that a network that drops
    connections silently does not add a timeout per package.

    Args:
        statuses: The configured packages with their state.

    Returns:
        The updates found, and the packages and launcher whose check failed.
    """
    try:
        outdated = read_installed_tools(outdated=True)
    except (UvNotFoundError, UvError) as error:
        _logger.warning("The check for updates with uv failed: %s", error)
        outdated = None
    latest = (
        {}
        if outdated is None
        else {
            canonicalize_name(tool.name): tool.upgrade_version
            for tool in outdated.tools.values()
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
            elif version := latest.get(canonicalize_name(package.distribution)):
                updates[package.id] = PackageUpdate(Source.PYPI, version)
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
            _logger.warning("%s", error)
            failed.append(package.id)
            if isinstance(error, UvTimeoutError):
                unanswered_hosts.add(host)
            continue
        if tag is not None:
            updates[package.id] = PackageUpdate(Source.GIT, tag)
    return UpdateCheck(
        updates=updates,
        failed=tuple(failed),
        launcher=None if outdated is None else find_update(outdated),
        launcher_failed=outdated is None,
    )


def _newer_tag(package: PackageDefinition, url: str, tool: InstalledTool) -> str | None:
    requirement = tool.requirement
    installed_tag = (
        requirement.revision if isinstance(requirement, GitRequirement) else None
    )
    tag = git.find_release_tag(
        url, package.version, name=package.distribution, verb=_VERB
    )
    return tag if git.is_newer_tag(tag, installed_tag) else None
