"""Launching applications of installed tools."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import IO, Any

from perutzms_launcher import logs, system
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.errors import TRY_AGAIN, LaunchError

EARLY_EXIT_TIMEOUT = 3.0
"""Seconds to wait after a launch for an application that stops with an error."""

_OUTPUT_TAIL_CHARACTERS = 4000

_logger = logging.getLogger(__name__)


def launch(
    application: ApplicationDefinition,
    tool_name: str,
    executables: Mapping[str, Path],
    *,
    early_exit_timeout: float = EARLY_EXIT_TIMEOUT,
) -> subprocess.Popen[Any]:
    """Start an application and check that it does not fail at once.

    The application starts without a console window and keeps running when the
    launcher exits. Its output goes to a file per application in the launcher's
    log directory, which each launch overwrites. If that file cannot be opened, the
    application starts without it and its output is lost. The call waits up to
    `early_exit_timeout` seconds: an application that stops with an error within
    that time failed.

    Args:
        application: The application to launch.
        tool_name: Name of the tool that contains the application, for messages.
        executables: Paths of the tool's executables, keyed by entry point name.
        early_exit_timeout: Seconds to wait for an early failure.

    Returns:
        The started process. It may still be running, or have finished without
        an error. Keep it while the application runs: Python warns when a
        process object is discarded before the process has finished.

    Raises:
        ValueError: If the application is install-only.
        LaunchError: If there is no executable for the application's entry
            point, or it cannot be started.
        LaunchError: If the application stops with an error within
            `early_exit_timeout` seconds.
    """
    if application.entry_point is None:
        raise ValueError(
            f"The application {application.id!r} is install-only and has nothing "
            "to launch."
        )
    executable = executables.get(application.entry_point)
    if executable is None:
        available = ", ".join(repr(name) for name in executables) or "none"
        _logger.warning(
            "Tool %s has no executable %r; it has: %s",
            tool_name,
            application.entry_point,
            available,
        )
        raise LaunchError(
            f"{application.name} could not be started, because the installed "
            f"{tool_name} has no program named {application.entry_point!r}. Check "
            f"the field 'entry_point' in the definition, or update {tool_name}.",
            output_path=None,
        )

    output_path = (
        system.user_log_directory() / "applications" / f"{application.entry_point}.log"
    )
    output = _open_output(output_path)
    _logger.info("Launching %s from %s", application.entry_point, executable)
    try:
        process = subprocess.Popen(
            [str(executable)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL if output is None else output,
            stderr=subprocess.STDOUT,
            creationflags=system.hidden_process_flags(),
        )
    except OSError as error:
        _logger.warning("%s could not be started: %s", executable, error)
        raise LaunchError(
            f"{application.name} could not be started. Reinstall {tool_name}, then "
            "try again.",
            output_path=None,
        ) from error
    finally:
        if output is not None:
            output.close()

    try:
        returncode = process.wait(timeout=early_exit_timeout)
    except subprocess.TimeoutExpired:
        return process
    if returncode != 0:
        _logger.warning(
            "%s",
            logs.format_entry(
                f"{application.entry_point} stopped with exit code {returncode}",
                ("last output", "" if output is None else _read_tail(output_path)),
            ),
        )
        raise LaunchError(
            f"{application.name} stopped with an error right after it started. "
            f"{TRY_AGAIN}",
            output_path=None if output is None else output_path,
        )
    return process


def _open_output(path: Path) -> IO[bytes] | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open("wb")
    except OSError:
        _logger.warning("Could not open the output file %s", path, exc_info=True)
        return None


def _read_tail(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[-_OUTPUT_TAIL_CHARACTERS:]
