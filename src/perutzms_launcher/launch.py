"""Launching applications of installed tools."""

from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Any

from perutzms_launcher import logs, system
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.errors import TRY_AGAIN, LaunchError
from perutzms_launcher.installed import InstalledTool

EARLY_EXIT_TIMEOUT = 3.0
"""Seconds to wait after a launch for an application that stops with an error."""

_OUTPUT_TAIL_CHARACTERS = 4000

_logger = logging.getLogger(__name__)


def launch(
    application: ApplicationDefinition,
    tool: InstalledTool,
    *,
    early_exit_timeout: float = EARLY_EXIT_TIMEOUT,
) -> subprocess.Popen[Any]:
    """Start an application and check that it does not fail at once.

    The application's executable is taken from the installed tool. It starts
    without a console window and keeps running when the launcher exits. Its
    output goes to a file per application in the launcher's log directory,
    which each launch overwrites. The call waits up to `early_exit_timeout`
    seconds: an application that stops with an error within that time failed.

    Args:
        application: The application to launch.
        tool: The installed tool of the application's package.
        early_exit_timeout: Seconds to wait for an early failure.

    Returns:
        The started process. It may still be running, or have finished without
        an error. Keep it while the application runs: Python warns when a
        process object is discarded before the process has finished.

    Raises:
        ValueError: If the application is install-only.
        LaunchError: If the installed tool has no executable for the
            application's entry point, or it cannot be started.
        LaunchError: If the application stops with an error within
            `early_exit_timeout` seconds.
    """
    if application.entry_point is None:
        raise ValueError(
            f"The application {application.id!r} is install-only and has nothing "
            "to launch."
        )
    executable = tool.executables.get(application.entry_point)
    if executable is None:
        available = ", ".join(repr(name) for name in tool.executables) or "none"
        _logger.warning(
            "Tool %s %s has no executable %r; it has: %s",
            tool.name,
            tool.display_version,
            application.entry_point,
            available,
        )
        raise LaunchError(
            f"{application.name} could not be started, because the installed "
            f"{tool.name} {tool.display_version} has no program named "
            f"{application.entry_point!r}. Check the field 'entry_point' in the "
            f"definition, or update {tool.name}.",
            output_path=None,
        )

    output_path = (
        system.user_log_directory() / "applications" / f"{application.entry_point}.log"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    _logger.info("Launching %s from %s", application.entry_point, executable)
    try:
        with output_path.open("wb") as output:
            process = subprocess.Popen(
                [str(executable)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                creationflags=system.hidden_process_flags(),
            )
    except OSError as error:
        _logger.warning("%s could not be started: %s", executable, error)
        raise LaunchError(
            f"{application.name} could not be started. Reinstall {tool.name}, then "
            "try again.",
            output_path=None,
        ) from error

    try:
        returncode = process.wait(timeout=early_exit_timeout)
    except subprocess.TimeoutExpired:
        return process
    if returncode != 0:
        _logger.warning(
            "%s",
            logs.format_entry(
                f"{application.entry_point} stopped with exit code {returncode}",
                ("last output", _read_tail(output_path)),
            ),
        )
        raise LaunchError(
            f"{application.name} stopped with an error right after it started. "
            f"{TRY_AGAIN}",
            output_path=output_path,
        )
    return process


def _read_tail(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-_OUTPUT_TAIL_CHARACTERS:]
