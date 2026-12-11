"""Updating the launcher itself.

The launcher can update itself only where `uv tool upgrade` would move it to the
newest version: when the running launcher is the installed `uv` tool, installed
from a package index without a version constraint.

A running launcher cannot be upgraded, because its files are in use. So the
launcher starts a helper process with `start_update()` and quits. The helper runs
this module with `python -m perutzms_launcher.self_update <executable> <version>`:
it waits until the launcher has exited, upgrades it and starts it again. The
helper imports no Qt, so that it holds no files that the upgrade replaces.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION, __version__, operations, system
from perutzms_launcher.errors import TRY_AGAIN, LauncherError, LaunchError
from perutzms_launcher.installed import (
    InstalledTool,
    InstalledTools,
    read_installed_tools,
)
from perutzms_launcher.logs import configure_logging

CHECK_INTERVAL = 24 * 60 * 60
"""Seconds between two checks for a newer version while the launcher runs."""

WAIT_TIMEOUT = 60.0
"""Seconds the helper waits for the launcher to exit before it gives up."""

UPDATED_FROM_OPTION = "--updated-from"
"""Option with which the helper starts the launcher again, followed by the version
the launcher had before the update."""

_RETRY_INTERVAL = 0.25

# Not __name__, which is "__main__" when the helper runs.
_MODULE = "perutzms_launcher.self_update"

_logger = logging.getLogger(_MODULE)


def find_update() -> InstalledTool | None:
    """Return the installed launcher if a newer version of it is available.

    Asks `uv tool list --outdated`. Without network and without a cached answer,
    `uv` either leaves the launcher out, which gives None, or fails.

    Returns:
        The installed tool of the running launcher, with the newer version in
        `latest`. None if the launcher is up to date, if the running launcher is
        not the installed tool, or if it was installed with a version constraint,
        from git or from a folder, which `uv tool upgrade` would not move to the
        newest version.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If `uv tool list` fails, for example without network, or its
            output cannot be read.
    """
    tool = running_launcher(read_installed_tools(outdated=True))
    if tool is None or tool.requirement is not None or tool.latest is None:
        return None
    return tool


def restart_message(arguments: Sequence[str]) -> str | None:
    """Return the message that says whether the update helper updated the launcher.

    Args:
        arguments: The launcher's command line arguments. After an update, the
            helper passes `UPDATED_FROM_OPTION` and the version before it.

    Returns:
        The message, or None if the launcher was not started by the helper.
    """
    try:
        previous = arguments[arguments.index(UPDATED_FROM_OPTION) + 1]
    except ValueError, IndexError:
        return None
    if previous != __version__:
        return f"The launcher was updated to version {__version__}."
    return (
        f"The launcher could not be updated and is still at version {__version__}. "
        "Try again later. If it fails again, the log has the details: choose "
        '"Show log" in the strip\'s menu.'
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
    """Upgrade the launcher after it has exited, then start it again.

    Waits until the launcher's executable is no longer in use, which is the case
    only when all of the launcher's processes have exited, and until the
    launcher's lock is free. Holds the lock during the upgrade, so that a
    launcher started meanwhile does not show its strip; it still holds its
    executable until it has exited, which can make the upgrade fail. The
    launcher is started again also when the upgrade fails, with
    `UPDATED_FROM_OPTION` and `version`, so that it can tell whether it was
    updated. If the launcher does not exit within
    `timeout` seconds, nothing is upgraded or started. Failures are logged.

    Args:
        executable: The launcher's executable in `uv`'s folder of executables.
        version: The version of the launcher before the update.
        timeout: Seconds to wait for the launcher to exit and its lock to be free.
    """
    deadline = time.monotonic() + timeout
    while _in_use(executable):
        if time.monotonic() >= deadline:
            _logger.warning(
                "The launcher did not exit within %g s, not updated", timeout
            )
            return
        time.sleep(_RETRY_INTERVAL)
    while (lock := system.lock_instance()) is None:
        if time.monotonic() >= deadline:
            _logger.warning(
                "Another launcher holds the lock after %g s, not updated", timeout
            )
            return
        time.sleep(_RETRY_INTERVAL)
    try:
        _logger.info("Updating the launcher from %s", version)
        operations.upgrade(DISTRIBUTION)
    except LauncherError as error:
        _logger.warning("The launcher could not be updated: %s", error)
    except Exception:
        _logger.exception("The launcher update stopped with an unexpected error")
    finally:
        lock.release()
    _logger.info("Starting the launcher again: %s", executable)
    try:
        subprocess.Popen(
            [str(executable), UPDATED_FROM_OPTION, version],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=system.hidden_process_flags(),
        )
    except OSError:
        _logger.exception("The launcher could not be started again")


def main(arguments: list[str] | None = None) -> int:
    """Run the helper: set up the log file and apply the update.

    Args:
        arguments: The executable and the version, as `start_update()` passes
            them. Taken from the command line if None.

    Returns:
        The exit code: 0, or 1 after an unexpected error, which is logged.
    """
    configure_logging()
    try:
        executable, version = sys.argv[1:] if arguments is None else arguments
        apply_update(Path(executable), version)
    except Exception:
        _logger.exception("The launcher update stopped with an unexpected error")
        return 1
    return 0


def _in_use(path: Path) -> bool:
    try:
        with path.open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except PermissionError:
        return True


def _runs_in(environment: Path) -> bool:
    try:
        return os.path.samefile(sys.prefix, environment)
    except OSError:
        return False


if __name__ == "__main__":
    sys.exit(main())
