"""Updating the launcher itself.

The launcher can update itself only when the running launcher is the installed `uv`
tool, installed from a package index without a version constraint, or with one that
the newest version satisfies.

A running launcher cannot be updated, because its files are in use. So the
launcher starts a helper process with `start_update()` and quits. The helper runs
this module with `python -m perutzms_launcher.self_update <executable> <version>`:
it waits until the launcher has exited, updates it and starts it again. The helper
runs with the Python of the launcher's own environment, which `uv` keeps and changes
in place. The helper imports no Qt, so that it holds no files that the update
replaces. It must import everything it needs before the update, which can leave
packages missing.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import canonicalize_name

from perutzms_launcher import (
    DISTRIBUTION,
    REPAIR_COMMAND,
    UNKNOWN_VERSION,
    __version__,
    operations,
    system,
)
from perutzms_launcher.configuration import load_default_configuration
from perutzms_launcher.cooldown import combine_cooldowns
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import TRY_AGAIN, LauncherError, LaunchError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    UrlRequirement,
    read_installed_tools,
)
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.settings import load_settings
from perutzms_launcher.start import STARTUP_FAILED_EXIT_CODE

WAIT_TIMEOUT = 60.0
"""Seconds the helper waits for the launcher to exit before it gives up."""

UPDATED_FROM_OPTION = "--updated-from"
"""Option with which the helper starts the launcher again, followed by the version
the launcher had before the update."""

RESTART_TIMEOUT = 10.0
"""Seconds the helper waits for a restarted launcher that ends with an error."""

_RETRY_INTERVAL = 0.25
# Distinct from the strip's title, so a second start activates the strip instead
# of this message.
_TITLE = "PerutzMS Launcher update"

# Not __name__, which is "__main__" when the helper runs.
_MODULE = "perutzms_launcher.self_update"

_logger = logging.getLogger(_MODULE)


def find_update(outdated: InstalledTools) -> InstalledTool | None:
    """Return the installed launcher if a newer version of it is available.

    Args:
        outdated: The outdated tools, as `read_outdated_tools()` returns
            them. Without network and without a cached answer, `uv`
            leaves the launcher out of them, which gives None.

    Returns:
        The installed tool of the running launcher, with the newer version in
        `upgrade_version`. None if the launcher is up to date, if the running
        launcher is not the installed tool, if the tool has no executable named after
        the launcher's package, which the helper needs to start it again, or if an
        update would not install the newer version: with a version constraint that
        excludes it, or for an installation from git or from a folder.
    """
    tool = running_launcher(outdated)
    if (
        tool is None
        or tool.upgrade_version is None
        or DISTRIBUTION not in tool.executables
    ):
        return None
    return tool


@dataclass(frozen=True)
class RestartOutcome:
    """Whether the update helper updated the launcher before starting it again."""

    updated: bool
    """True if the launcher now runs at another version than before the update."""

    message: str
    """Message for the user that says what happened."""


def restart_outcome(arguments: Sequence[str]) -> RestartOutcome | None:
    """Return whether the update helper updated the launcher, with a message.

    Args:
        arguments: The launcher's command line arguments. After an update, the
            helper passes `UPDATED_FROM_OPTION` and the version before it.

    Returns:
        The outcome, or None if the launcher was not started by the helper.
    """
    try:
        previous = arguments[arguments.index(UPDATED_FROM_OPTION) + 1]
    except ValueError, IndexError:
        return None
    if __version__ == UNKNOWN_VERSION:
        return RestartOutcome(
            updated=False,
            message=(
                "The launcher could not be updated, and its installation is damaged. "
                "Press Ctrl+C now to copy this message, then quit the launcher and run "
                f"this command in PowerShell:\n\n{REPAIR_COMMAND}"
            ),
        )
    if previous != __version__:
        return RestartOutcome(
            updated=True,
            message=f"The launcher was updated to version {__version__}.",
        )
    return RestartOutcome(
        updated=False,
        message=(
            "The launcher could not be updated and is still at version "
            f"{__version__}. Try again later. If it fails again, the log has the "
            'details: choose "Show log" in the strip\'s menu.'
        ),
    )


def running_launcher(installed: InstalledTools) -> InstalledTool | None:
    """Return the installed tool of the launcher if it is the launcher that runs.

    The running launcher is the installed tool if it runs in the tool's
    environment. A launcher that runs from elsewhere, such as a developer's copy,
    must not update or register the installed one.

    Args:
        installed: The installed tools.

    Returns:
        The installed tool of the launcher, or None if the launcher is not
        installed as a `uv` tool or the running launcher is another copy.
    """
    for tool in installed.tools.values():
        if canonicalize_name(tool.name) == DISTRIBUTION:
            return tool if _runs_in(tool.directory) else None
    return None


def start_update(tool: InstalledTool) -> None:
    """Start the helper that updates the launcher once the launcher has exited.

    The helper runs hidden and, on Windows, keeps running when the launcher
    exits. Quit the launcher right after this call: the helper gives up if the
    launcher has not exited within `WAIT_TIMEOUT` seconds.

    Args:
        tool: The installed tool of the running launcher, as `find_update()`
            returns it. Its executable has the name of the launcher's package.

    Raises:
        LaunchError: If the helper cannot be started.
    """
    try:
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                _MODULE,
                str(tool.executables[DISTRIBUTION]),
                tool.version,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=system.hidden_process_flags(),
        )
    except OSError as error:
        _logger.warning("The update helper could not be started: %s", error)
        raise LaunchError(
            f"The launcher update could not be started. {TRY_AGAIN}",
            output_path=None,
        ) from error


def apply_update(
    executable: Path, version: str, *, timeout: float = WAIT_TIMEOUT
) -> None:
    """Update the launcher after it has exited, then start it again.

    Waits until the launcher's executable is no longer in use, which is the case
    only when all of the launcher's processes have exited, and until the
    launcher's lock is free. Holds the lock during the update, so that a
    launcher started meanwhile does not show its strip; it still holds its
    executable until it has exited, and then nothing is updated. The release
    cooldowns are those of the saved settings and the default configuration; those
    that `uv` stored with the launcher no longer apply. A version constraint and
    extras of the installed launcher are kept. The launcher is started again also
    when the update fails, with
    `UPDATED_FROM_OPTION` and `version`, so that it can tell whether it was
    updated. If the launcher does not exit within
    `timeout` seconds, nothing is updated or started. Failures are logged. If
    no launcher is started, a message box says why. It gives the repair command if
    the launcher cannot be started, or ends with an error within
    `RESTART_TIMEOUT` seconds without having told the user.

    Args:
        executable: The launcher's executable in `uv`'s folder of executables.
        version: The version of the launcher before the update.
        timeout: Seconds to wait for the launcher to exit and its lock to be free.
    """
    deadline = time.monotonic() + timeout
    while system.is_in_use(executable):
        if time.monotonic() >= deadline:
            _logger.warning(
                "The launcher did not exit within %g s, not updated", timeout
            )
            system.show_message_box(
                _TITLE,
                "The launcher was not updated because it did not close in time. "
                "Wait a few minutes, start the launcher and try the update again. "
                "If it says that it is already running, restart the computer first.",
            )
            return
        time.sleep(_RETRY_INTERVAL)
    while (lock := system.lock_instance()) is None:
        if time.monotonic() >= deadline:
            _logger.warning(
                "Another launcher holds the lock after %g s, not updated", timeout
            )
            system.show_message_box(
                _TITLE,
                "The launcher was not updated because another copy of it is still "
                "running. Close it and try the update again.",
            )
            return
        time.sleep(_RETRY_INTERVAL)
    try:
        _logger.info("Updating the launcher from %s", version)
        settings = load_settings()
        default_configuration, _ = load_default_configuration()
        cooldowns = combine_cooldowns(
            settings.cooldown,
            default_configuration.cooldowns,
            settings.package_cooldowns,
        )
        operations.update(
            _installed_definition(), cooldowns=cooldowns, executables=[executable]
        )
    except LauncherError as error:
        _logger.warning("The launcher could not be updated: %s", error)
    except Exception:
        _logger.exception("The launcher update stopped with an unexpected error")
    finally:
        lock.release()
    _logger.info("Starting the launcher again: %s", executable)
    try:
        process = subprocess.Popen(
            [str(executable), UPDATED_FROM_OPTION, version],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=system.hidden_process_flags(),
        )
    except OSError:
        _logger.exception("The launcher could not be started again")
    else:
        try:
            returncode = process.wait(timeout=RESTART_TIMEOUT)
        except subprocess.TimeoutExpired:
            return
        if returncode == 0:
            return
        _logger.error("The restarted launcher ended with exit code %s", returncode)
        if returncode == STARTUP_FAILED_EXIT_CODE:
            return
    system.show_message_box(
        _TITLE,
        "The launcher closed for an update and could not be started again. "
        "Press Ctrl+C now to copy this message, then close it before running "
        f"this command in PowerShell:\n\n{REPAIR_COMMAND}",
        error=True,
    )


def main(arguments: list[str] | None = None) -> int:
    """Run the helper: set up the log file and apply the update.

    Continues without a log file if it cannot be opened. Unexpected errors are
    logged and shown in a message box.

    Args:
        arguments: The executable and the version, as `start_update()` passes
            them. Taken from the command line if None.

    Returns:
        The exit code: 0, or 1 after an unexpected error.
    """
    try:
        log_file: Path | None = configure_logging()
    except OSError:
        _logger.warning(
            "Could not open the log file for the launcher update", exc_info=True
        )
        log_file = None
    try:
        executable, version = sys.argv[1:] if arguments is None else arguments
        apply_update(Path(executable), version)
    except Exception as error:
        _logger.exception("The launcher update stopped with an unexpected error")
        log_note = (
            f"Log folder: {system.user_log_directory()}"
            if log_file is not None
            else (
                f"The log file in {system.user_log_directory()} could not be opened.\n"
                f"Details: {type(error).__name__}: {error}"
            )
        )
        system.show_message_box(
            _TITLE,
            "The launcher closed for an update, which stopped with an unexpected "
            "problem. Press Ctrl+C now to copy this message, then close it and "
            "start the launcher again.\n\n"
            f"{log_note}\n\n"
            "If it does not start, make sure it is closed and run "
            f"this command in PowerShell:\n\n{REPAIR_COMMAND}",
            error=True,
        )
        return 1
    return 0


def _installed_definition() -> PackageDefinition:
    tool = running_launcher(read_installed_tools())
    if tool is None or isinstance(tool.requirement, (GitRequirement, UrlRequirement)):
        raise LauncherError(
            "The running launcher is not installed as a uv tool from a package index."
        )
    return PackageDefinition(
        id=DISTRIBUTION,
        distribution=DISTRIBUTION,
        source=Source.PYPI,
        url=None,
        tag=None,
        extras=tool.extras,
        version=tool.requirement,
        applications={},
    )


def _runs_in(environment: Path) -> bool:
    try:
        return os.path.samefile(sys.prefix, environment)
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(main())
