"""What the strip shows, and which actions each application offers.

One refresh loads the configuration, reads the installed tools and reconciles
them. The launcher does a refresh at start, on request and after every operation.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from perutzms_launcher import DISTRIBUTION
from perutzms_launcher.configuration import load_configuration
from perutzms_launcher.definitions import (
    ApplicationDefinition,
    PackageDefinition,
    Source,
)
from perutzms_launcher.errors import DefinitionError, UvError, UvNotFoundError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    read_installed_tools,
)
from perutzms_launcher.operations import (
    install,
    reinstall,
    uninstall,
    update_to_newest_tag,
    upgrade,
)
from perutzms_launcher.reconcile import PackageState, reconcile
from perutzms_launcher.self_update import running_launcher
from perutzms_launcher.system import autostart_available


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
    """Install the package again, to apply an installation change."""
    UNINSTALL = "uninstall"


OPERATIONS = frozenset(
    {Action.INSTALL, Action.UPDATE, Action.REINSTALL, Action.UNINSTALL}
)
"""The actions that change installed tools. Only one of them runs at a time."""


@dataclass(frozen=True)
class StripApplication:
    """An application shown in the strip, with its state and actions.

    Attributes:
        application: Definition of the application.
        package: Definition of the application's package.
        state: Installation state of the package, or None if it is unknown
            because `uv` could not be asked.
        installed: The installed tool of the package, or None if it is not
            installed or its state is unknown.
        click: The action of a left-click.
        actions: The actions of the context menu, in the order they are shown.
    """

    application: ApplicationDefinition
    package: PackageDefinition
    state: PackageState | None
    installed: InstalledTool | None
    click: Action
    actions: tuple[Action, ...]


@dataclass(frozen=True)
class StripState:
    """Everything the strip shows after a refresh.

    Attributes:
        applications: The visible applications, in the order of the configuration.
        problems: Problems with the definition files.
        unreferenced: Installed tools that no configured package installs, except
            the launcher itself.
        broken: Names of broken tools that no configured package installs, except
            the launcher itself. A broken tool of a configured package shows as
            not installed instead.
        uv_problem: The error if `uv` is missing or its list of tools could not
            be read, otherwise None. Then the state of every package is unknown.
        autostart_executable: The executable to start at sign-in: the running
            launcher's. None if starting at sign-in cannot be turned on or off:
            outside Windows, if the running launcher is not the installed `uv`
            tool, or if the installed tools are unknown.
    """

    applications: tuple[StripApplication, ...]
    problems: tuple[DefinitionError, ...]
    unreferenced: tuple[InstalledTool, ...]
    broken: tuple[str, ...]
    uv_problem: UvNotFoundError | UvError | None
    autostart_executable: Path | None


def refresh() -> StripState:
    """Read the configuration and the installed tools, and derive the strip.

    Hidden applications are left out of the strip, but their package is still
    reconciled. If `uv` is missing or fails, the configuration is still shown,
    and only the information and documentation actions are available.

    Returns:
        What the strip shows.
    """
    configuration = load_configuration()
    try:
        installed = read_installed_tools()
    except (UvNotFoundError, UvError) as error:
        statuses = [
            (package, None, None) for package in configuration.packages.values()
        ]
        return StripState(
            applications=_applications(statuses),
            problems=configuration.problems,
            unreferenced=(),
            broken=(),
            uv_problem=error,
            autostart_executable=None,
        )
    reconciliation = reconcile(configuration, installed)
    return StripState(
        applications=_applications(
            (status.package, status.state, status.installed)
            for status in reconciliation.packages.values()
        ),
        problems=configuration.problems,
        unreferenced=reconciliation.unreferenced,
        broken=reconciliation.broken,
        uv_problem=None,
        autostart_executable=_autostart_executable(installed),
    )


def run_operation(application: StripApplication, action: Action) -> None:
    """Install, update, reinstall or uninstall the package of an application.

    Blocks until `uv` has finished, which may take minutes.

    Args:
        application: The application whose package the operation acts on.
        action: One of `OPERATIONS`.

    Raises:
        ValueError: If the action is not an operation, or updates or uninstalls
            a package that is not installed.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the operation fails.
    """
    match action:
        case Action.INSTALL:
            install(application.package)
        case Action.REINSTALL:
            reinstall(application.package)
        case Action.UPDATE if application.package.follows_tags:
            update_to_newest_tag(application.package, _installed_tag(application))
        case Action.UPDATE:
            upgrade(_tool_name(application))
        case Action.UNINSTALL:
            uninstall(_tool_name(application))
        case _:
            raise ValueError(f"{action} is not an operation.")


def _tool_name(application: StripApplication) -> str:
    if application.installed is None:
        raise ValueError(f"{application.package.id} is not installed.")
    return application.installed.name


def _installed_tag(application: StripApplication) -> str | None:
    if application.installed is None:
        raise ValueError(f"{application.package.id} is not installed.")
    requirement = application.installed.requirement
    if application.state is not PackageState.INSTALLED or not isinstance(
        requirement, GitRequirement
    ):
        return None
    return requirement.revision


def _applications(
    statuses: Iterable[
        tuple[PackageDefinition, PackageState | None, InstalledTool | None]
    ],
) -> tuple[StripApplication, ...]:
    return tuple(
        StripApplication(
            application=application,
            package=package,
            state=state,
            installed=tool,
            click=_click(application, state),
            actions=_actions(application, package, state),
        )
        for package, state, tool in statuses
        for application in package.applications.values()
        if application.visible
    )


def _click(application: ApplicationDefinition, state: PackageState | None) -> Action:
    if state is PackageState.NOT_INSTALLED:
        return Action.INSTALL
    if state is None or application.entry_point is None:
        return Action.INFORMATION
    return Action.LAUNCH


def _actions(
    application: ApplicationDefinition,
    package: PackageDefinition,
    state: PackageState | None,
) -> tuple[Action, ...]:
    actions = [Action.INFORMATION]
    if application.documentation is not None:
        actions.append(Action.DOCUMENTATION)
    if state is PackageState.NOT_INSTALLED:
        actions.append(Action.INSTALL)
    elif state is not None:
        if package.source != Source.GIT or package.follows_tags:
            actions.append(Action.UPDATE)
        if state is PackageState.INSTALLATION_CHANGE:
            actions.append(Action.REINSTALL)
        actions.append(Action.UNINSTALL)
    return tuple(actions)


def _autostart_executable(installed: InstalledTools) -> Path | None:
    if not autostart_available():
        return None
    launcher = running_launcher(installed)
    return None if launcher is None else launcher.executables.get(DISTRIBUTION)
