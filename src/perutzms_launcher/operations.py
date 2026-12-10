"""Install, reinstall, uninstall and upgrade packages with `uv tool`.

A failed call raises `UvError` with a message that says what to do: for the known
git failures, for files that are in use, for a timeout, and otherwise a general
one. The output of `uv` stays on the error and in the log.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from perutzms_launcher import uv
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import TRY_AGAIN, UvError, UvTimeoutError

_GIT_DOWNLOAD_URL = "https://git-scm.com/downloads"

_GIT_MISSING = re.compile(r"Git executable not found")
_REPOSITORY_NOT_REACHABLE = re.compile(
    r"could not read Username for|fatal: repository '[^']*' not found"
    r"|Authentication failed for|Could not read from remote repository"
)
_TAG_NOT_FOUND = re.compile(r"couldn't find remote ref refs/tags/")
_FILES_IN_USE = re.compile(r"\(os error (5|32)\)")


def install(package: PackageDefinition) -> None:
    """Install a package as a `uv` tool, from its configured source.

    Args:
        package: Definition of the package.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails.
    """
    _run_install(package, reinstall=False)


def reinstall(package: PackageDefinition) -> None:
    """Install a package again, to apply an installation change.

    The installed tool is replaced by one from the configured source, with the
    configured extras and version constraint.

    Args:
        package: Definition of the package.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails.
    """
    _run_install(package, reinstall=True)


def uninstall(tool_name: str) -> None:
    """Uninstall an installed tool.

    Args:
        tool_name: Name of the tool, as `uv tool list` reports it. Works for tools
            that no configuration references, too.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the uninstallation fails.
    """
    _run(["tool", "uninstall", tool_name], tool_name, "uninstalled")


def upgrade(tool_name: str) -> None:
    """Upgrade an installed tool to the newest version its installation allows.

    A tool installed from a git tag stays at that tag.

    Args:
        tool_name: Name of the tool, as `uv tool list` reports it. Works for tools
            that no configuration references, too.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the upgrade fails.
    """
    _run(["tool", "upgrade", tool_name], tool_name, "updated")


def _run_install(package: PackageDefinition, *, reinstall: bool) -> None:
    arguments = ["tool", "install", "--managed-python"]
    if reinstall:
        arguments.append("--reinstall")
    arguments.append(_requirement(package))
    verb = "reinstalled" if reinstall else "installed"
    _run(arguments, package.distribution, verb)


def _requirement(package: PackageDefinition) -> str:
    requirement = package.distribution
    if package.extras:
        requirement += f"[{','.join(package.extras)}]"
    if package.source == Source.GIT:
        return f"{requirement} @ git+{package.url}@{package.tag}"
    if package.version is not None:
        requirement += str(package.version)
    return requirement


def _run(arguments: Sequence[str], name: str, verb: str) -> None:
    try:
        uv.run_uv(arguments, timeout=uv.INSTALL_TIMEOUT)
    except UvTimeoutError as error:
        raise UvTimeoutError(
            f"{name} could not be {verb}, because it did not finish in time and was "
            f"stopped. {TRY_AGAIN}",
            command=error.command,
            returncode=error.returncode,
            stdout=error.stdout,
            stderr=error.stderr,
        ) from error
    except UvError as error:
        if error.returncode is None:
            raise
        raise UvError(
            _failure_message(error.stderr, name, verb),
            command=error.command,
            returncode=error.returncode,
            stdout=error.stdout,
            stderr=error.stderr,
        ) from error


def _failure_message(stderr: str, name: str, verb: str) -> str:
    if _GIT_MISSING.search(stderr):
        return (
            f"{name} could not be {verb}, because it comes from a git repository "
            f"and the program Git is not installed. Install Git from "
            f"{_GIT_DOWNLOAD_URL}, then try again."
        )
    if _REPOSITORY_NOT_REACHABLE.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository could not be "
            "reached. Either the repository address in the definition is wrong, or "
            "the repository is private and Git on this computer has no sign-in for "
            "it. Check the address. For a private repository, ask the facility how "
            "to set up access, then try again."
        )
    if _TAG_NOT_FOUND.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository has no "
            "release tag with the name given in the definition. Check the field "
            "'tag' in the definition."
        )
    if _FILES_IN_USE.search(stderr):
        return (
            f"{name} could not be {verb}, because some of its files are in use. "
            f"Close {name} if it is running, then try again."
        )
    return f"{name} could not be {verb}. {TRY_AGAIN}"
