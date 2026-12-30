"""What the strip shows, and which actions each application offers.

One refresh loads the configuration, reads the installed tools and reconciles
them. The launcher does a refresh at start, on request and after every operation.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION
from perutzms_launcher.configuration import load_configuration
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import (
    ApplicationDefinition,
    PackageDefinition,
    Source,
)
from perutzms_launcher.errors import (
    DefinitionError,
    LauncherError,
    UnreadableToolListError,
    UvError,
    UvNotFoundError,
)
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    find_programs,
    read_installed_tools,
)
from perutzms_launcher.operations import (
    install,
    reinstall,
    repair,
    uninstall,
    update,
    update_to_newest_tag,
    upgrade,
)
from perutzms_launcher.reconcile import PackageState, PackageStatus, reconcile
from perutzms_launcher.self_update import running_launcher
from perutzms_launcher.system import autostart_available
from perutzms_launcher.updates import PackageUpdate, UpdateCheck


class Action(StrEnum):
    """An action that the user can start on an application."""

    LAUNCH = "launch"
    INFORMATION = "information"
    DOCUMENTATION = "documentation"
    INSTALL = "install"
    UPDATE = "update"
    """Upgrade the installed tool to the newest version its installation allows.

    A git package that follows release tags is reinstalled at its newest one. A
    git package with a fixed `tag` has no update. A changed configuration is
    applied by a reinstall, not by an update."""
    REINSTALL = "reinstall"
    """Install the package again, for example to apply an installation change or
    to repair a tool. Also installs the newest version that the definition and
    the release cooldown allow, which can be older than the installed one."""
    UNINSTALL = "uninstall"


OPERATIONS = frozenset(
    {Action.INSTALL, Action.UPDATE, Action.REINSTALL, Action.UNINSTALL}
)
"""The actions that change installed tools. Only one of them runs at a time."""


class Badge(StrEnum):
    """What the badge on the icon of an application says."""

    UPDATE = "update"
    NOT_INSTALLED = "not-installed"
    INSTALLATION_CHANGE = "installation-change"
    BROKEN = "broken"
    UNKNOWN = "unknown"


class UpdateNotice(StrEnum):
    """How the strip announces a newer version of the launcher."""

    CARD = "card"
    """A card beside the strip, and the dot on the menu button."""
    DOT = "dot"
    """Only the dot, because the user chose "Later" for this version."""


@dataclass(frozen=True)
class StripApplication:
    """An application shown in the strip, with its state and actions.

    Attributes:
        application: Definition of the application.
        package: Definition of the application's package.
        state: Installation state of the package, or None if it is unknown
            because `uv` could not be asked.
        installed: The installed tool of the package, or None if it is not
            installed, it is broken or its state is unknown.
        click: The action of a left-click.
        actions: The actions of the context menu, in the order they are shown.
        update: The newer version or tag of the package that the last check
            found, or None if none is known. Update may install a newer one.
            Set by `with_updates()`.
        executables: Paths of the package's executables, keyed by entry point
            name, only for starting the application. May be known while the state
            is unknown.
    """

    application: ApplicationDefinition
    package: PackageDefinition
    state: PackageState | None
    installed: InstalledTool | None
    click: Action
    actions: tuple[Action, ...]
    update: PackageUpdate | None = None
    executables: Mapping[str, Path] = field(default_factory=dict)

    @property
    def badge(self) -> Badge | None:
        """The badge of the icon, or None if the tool is installed and up to date."""
        match self.state:
            case PackageState.NOT_INSTALLED:
                return Badge.NOT_INSTALLED
            case PackageState.INSTALLATION_CHANGE:
                return Badge.INSTALLATION_CHANGE
            case PackageState.BROKEN:
                return Badge.BROKEN
            case None:
                return Badge.UNKNOWN
        return None if self.update is None else Badge.UPDATE

    @property
    def suggested_operation(self) -> Action | None:
        """The operation that brings the tool up to date and as defined, if any."""
        match self.state:
            case PackageState.NOT_INSTALLED:
                return Action.INSTALL
            case PackageState.INSTALLATION_CHANGE | PackageState.BROKEN:
                return Action.REINSTALL
        return None if self.update is None else Action.UPDATE


@dataclass(frozen=True)
class StripState:
    """Everything the strip shows after a refresh.

    Attributes:
        applications: The visible applications, in the order of the configuration.
        packages: The configured packages with a visible application, with
            their state, for `updates.check_for_updates()`. Empty if the
            installed tools are unknown.
        problems: Problems with the definition files.
        unreferenced: Installed tools that no configured package installs, except
            the launcher itself.
        broken: Names of broken tools that no configured package installs, except
            the launcher itself. A broken tool of a configured package shows as
            broken in `applications` instead.
        uv_problem: The error if `uv` is missing or its list of tools could not
            be read, otherwise None. Then the state of every package is unknown.
        autostart_executable: The executable to start at sign-in: the running
            launcher's. None if starting at sign-in cannot be turned on or off:
            outside Windows, if the running launcher is not the installed `uv`
            tool, or if the installed tools are unknown. `autostart_problem` says
            why.
        cooldowns: Release cooldowns from the list of tools in days, keyed by
            canonical package name.
    """

    applications: tuple[StripApplication, ...]
    packages: tuple[PackageStatus, ...]
    problems: tuple[DefinitionError, ...]
    unreferenced: tuple[InstalledTool, ...]
    broken: tuple[str, ...]
    uv_problem: UvNotFoundError | UvError | None
    autostart_executable: Path | None
    cooldowns: Mapping[str, int]

    @property
    def autostart_problem(self) -> str:
        """Why starting at sign-in cannot be turned on or off, or `''` if it can."""
        if self.autostart_executable is not None:
            return ""
        if not autostart_available():
            return "Only available on Windows."
        if self.uv_problem is not None:
            return (
                "Not available, because the launcher cannot check which tools are "
                "installed."
            )
        return (
            "Not available, because the running launcher is not the one that is "
            "installed with uv."
        )


def refresh() -> StripState:
    """Read the configuration and the installed tools, and derive the strip.

    Hidden applications are left out of the strip, but their package is still
    reconciled. If `uv` is missing or fails, the configuration is still shown,
    and only the documentation and information actions are available. If only the
    format of `uv`'s list is unknown, the applications whose program is named in it
    and still exists can also be launched.

    Returns:
        What the strip shows.
    """
    configuration = load_configuration()
    try:
        installed = read_installed_tools()
    except (UvNotFoundError, UvError) as error:
        programs = (
            {
                canonicalize_name(name): executables
                for name, executables in find_programs(error.stdout).items()
            }
            if isinstance(error, UnreadableToolListError)
            else {}
        )
        return StripState(
            applications=_applications(
                (
                    package,
                    None,
                    None,
                    programs.get(canonicalize_name(package.distribution), {}),
                )
                for package in configuration.packages.values()
            ),
            packages=(),
            problems=configuration.problems,
            unreferenced=(),
            broken=(),
            uv_problem=error,
            autostart_executable=None,
            cooldowns=configuration.cooldowns,
        )
    reconciliation = reconcile(configuration, installed)
    return StripState(
        applications=_applications(
            (
                status.package,
                status.state,
                status.installed,
                {} if status.installed is None else status.installed.executables,
            )
            for status in reconciliation.packages.values()
        ),
        packages=tuple(
            status
            for status in reconciliation.packages.values()
            if any(app.visible for app in status.package.applications.values())
        ),
        problems=configuration.problems,
        unreferenced=reconciliation.unreferenced,
        broken=reconciliation.broken,
        uv_problem=None,
        autostart_executable=_autostart_executable(installed),
        cooldowns=configuration.cooldowns,
    )


def with_known_programs(previous: StripState | None, state: StripState) -> StripState:
    """Keep applications startable after a refresh that could not ask `uv`.

    An application whose programs are unknown gets those of its package from the
    strip before the refresh, only for starting it. Its state stays unknown. A
    program that no longer exists, for example after an uninstall, is not offered
    for starting.

    Args:
        previous: The strip before the refresh, or None at the first refresh.
        state: The strip after the refresh.

    Returns:
        The strip with `StripApplication.executables`, `click` and `actions` set, or
        `state` itself if the installed tools are known.
    """
    if previous is None or state.uv_problem is None:
        return state
    known = {
        canonicalize_name(application.package.distribution): application.executables
        for application in previous.applications
    }
    applications = []
    for application in state.applications:
        executables = application.executables or known.get(
            canonicalize_name(application.package.distribution), {}
        )
        click = _click(application.application, application.state, executables)
        applications.append(
            replace(
                application,
                executables=executables,
                click=click,
                actions=_actions(
                    application.application,
                    application.package,
                    application.state,
                    click,
                ),
            )
        )
    return replace(state, applications=tuple(applications))


def known_updates(previous: UpdateCheck | None, check: UpdateCheck) -> UpdateCheck:
    """Combine the result of a check for updates with the updates known before.

    A package whose check failed keeps the update known before, and so do the
    launcher and the default configuration, so that a check without network
    does not remove the badges or the notices.

    Args:
        previous: The updates known before the check, or None before the first
            check.
        check: The result of the check.

    Returns:
        The check, with the updates now known. Its failures are those of `check`.
    """
    if previous is None:
        return check
    kept = {
        package_id: previous.updates[package_id]
        for package_id in check.failed
        if package_id in previous.updates
    }
    return replace(
        check,
        updates={**kept, **check.updates},
        launcher=previous.launcher if check.launcher_failed else check.launcher,
        configuration=(
            previous.configuration
            if check.configuration_failed
            else check.configuration
        ),
    )


def update_notice(
    check: UpdateCheck | None, postponed_update: str | None
) -> UpdateNotice | None:
    """Return how to announce the known update of the launcher.

    Args:
        check: The updates now known, or None before the first check.
        postponed_update: The version for which the user chose "Later", or None.

    Returns:
        The kind of notice, or None if no update is known.
    """
    if check is None or check.launcher is None:
        return None
    if check.launcher.upgrade_version == postponed_update:
        return UpdateNotice.DOT
    return UpdateNotice.CARD


def without_cooldown_updates(check: UpdateCheck) -> UpdateCheck:
    """Forget the known updates that depend on the release cooldowns.

    These are the updates of the launcher and of the packages from PyPI. After a
    cooldown has changed, they may no longer be installable.

    Args:
        check: The updates known before the change.

    Returns:
        The check without these updates.
    """
    return replace(
        check,
        updates={
            package_id: update
            for package_id, update in check.updates.items()
            if update.source is not Source.PYPI
        },
        launcher=None,
    )


def with_updates(state: StripState, updates: Mapping[str, PackageUpdate]) -> StripState:
    """Mark the applications whose package has an update.

    An update is shown only while it still applies: the package is installed as
    configured, offers Update, and its installed version is older than the
    update. So the known updates can be marked again after every refresh, and
    an update done by hand or a changed definition removes them.

    Args:
        state: The strip after a refresh.
        updates: The known updates, keyed by package ID.

    Returns:
        The strip with `StripApplication.update` set.
    """
    return replace(
        state,
        applications=tuple(
            replace(
                application,
                update=_update(application, updates.get(application.package.id)),
            )
            for application in state.applications
        ),
    )


def updatable(state: StripState) -> tuple[StripApplication, ...]:
    """Return the packages that "Update all tools" updates.

    Args:
        state: The strip, with the updates marked by `with_updates()`.

    Returns:
        One application per package with an update: the first one shown.
    """
    first: dict[str, StripApplication] = {}
    for application in state.applications:
        if application.update is not None:
            first.setdefault(application.package.id, application)
    return tuple(first.values())


def update_packages(
    applications: Iterable[StripApplication], cooldowns: Cooldowns
) -> tuple[tuple[StripApplication, LauncherError], ...]:
    """Update the packages of the applications, one after another.

    A failed update does not stop the others. Blocks until the last one has
    finished, which may take minutes.

    Args:
        applications: One application per package to update.
        cooldowns: The release cooldowns.

    Returns:
        The applications whose update failed, with the error.
    """
    failures = []
    for application in applications:
        try:
            run_operation(application, Action.UPDATE, cooldowns)
        except LauncherError as error:
            failures.append((application, error))
    return tuple(failures)


def check_status(check: UpdateCheck, checked_at: datetime, now: datetime) -> str:
    """Return the text that tells when updates were last checked.

    Args:
        check: The result of the last check.
        checked_at: When the check ran.
        now: The current time. The text names the date of a check that did not
            run today.

    Returns:
        A sentence for the strip menu that says whether the check failed for
        the launcher, for any package or for the default configuration.
    """
    time_format = "%H:%M" if checked_at.date() == now.date() else "%Y-%m-%d %H:%M"
    when = checked_at.strftime(time_format)
    if check.failed or check.launcher_failed or check.configuration_failed:
        return f"Update check failed at {when} (see log)"
    return f"Updates checked at {when}"


def run_operation(
    application: StripApplication, action: Action, cooldowns: Cooldowns
) -> None:
    """Install, update, reinstall or uninstall the package of an application.

    A reinstall of a broken package repairs it. Blocks until `uv` has finished,
    which may take minutes.

    Args:
        application: The application whose package the operation acts on.
        action: One of `OPERATIONS`.
        cooldowns: The release cooldowns. An uninstall does not use them.

    Raises:
        ValueError: If the action is not an operation, updates, reinstalls or
            uninstalls a package that is not installed, or installs or updates a
            broken one.
        ToolInUseError: If the installed tool is running. Nothing is changed.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the operation fails.
    """
    if action not in OPERATIONS:
        raise ValueError(f"{action} is not an operation.")
    package = application.package
    if application.state is PackageState.BROKEN:
        if action is Action.REINSTALL:
            repair(package, cooldowns=cooldowns)
        elif action is Action.UNINSTALL:
            uninstall(package.distribution, executables=())
        else:
            raise ValueError(f"{package.id} is broken.")
        return
    if action is Action.INSTALL:
        install(package, cooldowns=cooldowns)
        return
    tool = application.installed
    if tool is None:
        raise ValueError(f"{package.id} is not installed.")
    executables = tuple(tool.executables.values())
    if action is Action.REINSTALL:
        reinstall(package, cooldowns=cooldowns, executables=executables)
    elif action is Action.UNINSTALL:
        uninstall(tool.name, executables=tool.programs)
    elif package.follows_tags:
        update_to_newest_tag(
            package,
            _installed_tag(application.state, tool),
            cooldowns=cooldowns,
            executables=executables,
        )
    elif package.source is Source.PYPI and application.state is PackageState.INSTALLED:
        update(package, cooldowns=cooldowns, executables=executables)
    else:
        upgrade(tool.name, cooldowns=cooldowns, executables=executables)


def _update(
    application: StripApplication, update: PackageUpdate | None
) -> PackageUpdate | None:
    if (
        update is None
        or application.state is not PackageState.INSTALLED
        or Action.UPDATE not in application.actions
        or not update.applies_to(application.installed)
    ):
        return None
    return update


def _installed_tag(state: PackageState | None, tool: InstalledTool) -> str | None:
    if state is not PackageState.INSTALLED or not isinstance(
        tool.requirement, GitRequirement
    ):
        return None
    return tool.requirement.revision


def _applications(
    statuses: Iterable[
        tuple[
            PackageDefinition,
            PackageState | None,
            InstalledTool | None,
            Mapping[str, Path],
        ]
    ],
) -> tuple[StripApplication, ...]:
    return tuple(
        StripApplication(
            application=application,
            package=package,
            state=state,
            installed=tool,
            click=(click := _click(application, state, executables)),
            actions=_actions(application, package, state, click),
            executables=executables,
        )
        for package, state, tool, executables in statuses
        for application in package.applications.values()
        if application.visible
    )


def _click(
    application: ApplicationDefinition,
    state: PackageState | None,
    executables: Mapping[str, Path],
) -> Action:
    if state is PackageState.NOT_INSTALLED:
        return Action.INSTALL
    if state is PackageState.BROKEN:
        return Action.REINSTALL
    if application.entry_point is None:
        return Action.INFORMATION
    if state is None:
        executable = executables.get(application.entry_point)
        if executable is None or not executable.is_file():
            return Action.INFORMATION
    return Action.LAUNCH


def _actions(
    application: ApplicationDefinition,
    package: PackageDefinition,
    state: PackageState | None,
    click: Action,
) -> tuple[Action, ...]:
    installed = state in (PackageState.INSTALLED, PackageState.INSTALLATION_CHANGE)
    actions = [] if click is Action.INFORMATION else [click]
    if installed and (package.source != Source.GIT or package.follows_tags):
        actions.append(Action.UPDATE)
    if application.documentation is not None:
        actions.append(Action.DOCUMENTATION)
    actions.append(Action.INFORMATION)
    if installed:
        actions.append(Action.REINSTALL)
    if installed or state is PackageState.BROKEN:
        actions.append(Action.UNINSTALL)
    return tuple(actions)


def _autostart_executable(installed: InstalledTools) -> Path | None:
    if not autostart_available():
        return None
    launcher = running_launcher(installed)
    return None if launcher is None else launcher.executables.get(DISTRIBUTION)
