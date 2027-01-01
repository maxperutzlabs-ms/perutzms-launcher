"""Launching applications of installed tools."""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from perutzms_launcher import logs, system
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.errors import TRY_AGAIN, LaunchError

EARLY_EXIT_TIMEOUT = 3.0
"""Seconds to wait after a launch for a window, or for an application that fails."""

_WINDOW_CHECK_INTERVAL = 0.1
"""Seconds between two checks for a window of a launched application."""

WATCH_TIME = 60.0
"""Seconds after its start in which an application that stops with an error failed.

Not longer, because an application may end with an error code when the user closes
it normally.
"""

_OUTPUT_TAIL_CHARACTERS = 4000

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class LaunchedApplication:
    """An application that `launch()` started.

    Keep it while the application runs: Python warns when a process object is
    discarded before the process has finished.

    Attributes:
        application: The definition of the application.
        process: The process, which may have finished.
        output_path: File with the output of the application, or None if its
            output is not saved. Another launch of the application overwrites it.
        started_at: Time of the start, from `time.monotonic()`.
    """

    application: ApplicationDefinition
    process: subprocess.Popen[Any]
    output_path: Path | None
    started_at: float

    @property
    def is_watched(self) -> bool:
        """Whether the application started less than `WATCH_TIME` seconds ago."""
        return time.monotonic() - self.started_at < WATCH_TIME

    @property
    def has_just_started(self) -> bool:
        """Whether it runs and started less than `EARLY_EXIT_TIMEOUT` seconds ago.

        Another click in this time is probably not meant to start it twice.
        """
        return (
            time.monotonic() - self.started_at < EARLY_EXIT_TIMEOUT
            and self.process.poll() is None
        )

    def find_failure(self) -> LaunchError | None:
        """Return the error if the application stopped with one soon after its start.

        Also writes the end of the application's output to the log in this case.

        Returns:
            The error to show, or None if the application still runs, finished
            without an error or is no longer watched.
        """
        returncode = self.process.poll()
        if not returncode or not self.is_watched:
            return None
        _logger.warning(
            "%s",
            logs.format_entry(
                f"{self.application.entry_point} stopped with exit code {returncode}",
                (
                    "last output",
                    "" if self.output_path is None else _read_tail(self.output_path),
                ),
            ),
        )
        return LaunchError(
            f"{self.application.name} stopped with an error shortly after it "
            f"started. {TRY_AGAIN}",
            output_path=self.output_path,
        )


def launch(
    application: ApplicationDefinition,
    tool_name: str,
    executables: Mapping[str, Path],
    *,
    early_exit_timeout: float = EARLY_EXIT_TIMEOUT,
) -> LaunchedApplication:
    """Start an application and wait until its window appears or it fails.

    The application starts without a console window and keeps running when the
    launcher exits. Its output goes to a file per application in the launcher's
    log directory, which each launch overwrites. If that file cannot be opened, the
    application starts without it and its output is lost. The call returns when the
    application shows a window or ends, but at the latest after
    `early_exit_timeout` seconds. Outside Windows, windows are not noticed. An
    application that stops with an error before the call returns failed. To notice
    a later failure, call `find_failure()` of the result from time to time while it
    is watched.

    Args:
        application: The application to launch.
        tool_name: Name of the tool that contains the application, for messages.
        executables: Paths of the tool's executables, keyed by entry point name.
        early_exit_timeout: Seconds to wait for a window or an early failure.

    Returns:
        The started application. It may still be running, or have finished
        without an error.

    Raises:
        ValueError: If the application is install-only.
        LaunchError: If there is no executable for the application's entry
            point, or it cannot be started.
        LaunchError: If the application stops with an error before it shows a
            window, within `early_exit_timeout` seconds.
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
    started_at = time.monotonic()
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

    launched = LaunchedApplication(
        application, process, None if output is None else output_path, started_at
    )
    if _keeps_running(process, started_at + early_exit_timeout):
        return launched
    if (error := launched.find_failure()) is not None:
        raise error
    return launched


def _keeps_running(process: subprocess.Popen[Any], deadline: float) -> bool:
    """Wait for a window, the end of the process or the deadline.

    Returns:
        False if the process has ended.
    """
    while (remaining := deadline - time.monotonic()) > 0:
        try:
            process.wait(timeout=min(_WINDOW_CHECK_INTERVAL, remaining))
        except subprocess.TimeoutExpired:
            if system.has_visible_window(process.pid):
                return True
        else:
            return False
    return process.poll() is None


def _open_output(path: Path) -> IO[bytes] | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        return path.open("wb")
    except OSError:
        _logger.warning("Could not open the output file %s", path, exc_info=True)
        return None


def _read_tail(path: Path) -> str:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        _logger.warning("Could not read the output file %s", path, exc_info=True)
        return ""
    return text[-_OUTPUT_TAIL_CHARACTERS:]
