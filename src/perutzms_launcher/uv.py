"""The runner: the only place that starts `uv`."""

from __future__ import annotations

import logging
import subprocess
import time
from collections.abc import Sequence

from perutzms_launcher import system
from perutzms_launcher.errors import LauncherError, UvError, UvNotFoundError

QUERY_TIMEOUT = 60.0
"""Timeout in seconds for calls that only read, such as `uv tool list`."""

INSTALL_TIMEOUT = 1200.0
"""Timeout in seconds for calls that install, which may include a git sign-in."""

_GLOBAL_ARGUMENTS = ("--color", "never")
_INSTALL_URL = "https://docs.astral.sh/uv/getting-started/installation/"
_TRY_AGAIN = (
    "Try again. If it fails again, send the launcher's log file to the facility."
)

_logger = logging.getLogger(__name__)


def run_uv(
    arguments: Sequence[str], *, timeout: float
) -> subprocess.CompletedProcess[str]:
    """Run `uv` with the given arguments and return its decoded output.

    `uv` runs without a console window, without input, and with `--color never`
    appended to the arguments. Its output is decoded as UTF-8, whatever the
    Python's default encoding is. Every call is logged with its exit code,
    duration and output.

    Args:
        arguments: Arguments after the `uv` executable, for example
            `["tool", "list"]`.
        timeout: Seconds after which `uv` is stopped. Use `QUERY_TIMEOUT` or
            `INSTALL_TIMEOUT`.

    Returns:
        The completed process, with the full argument list and the decoded
        standard output and error.

    Raises:
        TypeError: If `arguments` is a string.
        UvNotFoundError: If `uv` is not installed.
        UvError: If `uv` cannot be started, exceeds the timeout or exits with
            an error.
    """
    if isinstance(arguments, str):
        raise TypeError("arguments must be a sequence of arguments, not a string.")
    executable = system.find_uv()
    if executable is None:
        _logger.warning("uv was not found on the PATH or in its install folders.")
        raise UvNotFoundError(
            "The launcher needs the program uv, which was not found on this "
            f"computer. Install uv as described at {_INSTALL_URL}, then start "
            "the launcher again."
        )
    command = [str(executable), *arguments, *_GLOBAL_ARGUMENTS]
    start = time.monotonic()
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=system.hidden_process_flags(),
        )
    except subprocess.TimeoutExpired as error:
        stdout, stderr = _decode(error.stdout), _decode(error.stderr)
        _log_call(command, None, time.monotonic() - start, stdout, stderr)
        raise UvError(
            f"uv did not finish within {_describe_duration(timeout)} and was "
            f"stopped. {_TRY_AGAIN}",
            command=command,
            returncode=None,
            stdout=stdout,
            stderr=stderr,
        ) from error
    except OSError as error:
        _logger.warning("uv call %r could not be started: %s", command, error)
        raise UvError(
            f"The program uv at {executable} could not be started. Reinstall uv "
            f"as described at {_INSTALL_URL}.",
            command=command,
            returncode=None,
            stdout="",
            stderr="",
        ) from error

    _log_call(
        command,
        result.returncode,
        time.monotonic() - start,
        result.stdout,
        result.stderr,
    )
    if result.returncode != 0:
        raise UvError(
            f"uv could not complete the task. {_TRY_AGAIN}",
            command=command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    return result


def uv_version() -> str | None:
    """Return the version of the installed `uv`, such as `0.13.13`, or None."""
    try:
        result = run_uv(["--version"], timeout=QUERY_TIMEOUT)
    except LauncherError:
        return None
    parts = result.stdout.split()
    if len(parts) >= 2 and parts[0] == "uv":
        return parts[1]
    return None


def _log_call(
    command: list[str],
    returncode: int | None,
    duration: float,
    stdout: str,
    stderr: str,
) -> None:
    outcome = "timed out" if returncode is None else f"exited with {returncode}"
    _logger.log(
        logging.INFO if returncode == 0 else logging.WARNING,
        "uv call %r %s after %.1f s\nstdout:\n%s\nstderr:\n%s",
        command,
        outcome,
        duration,
        stdout,
        stderr,
    )


def _describe_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:g} seconds"
    minutes = round(seconds / 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


def _decode(output: bytes | str | None) -> str:
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""
