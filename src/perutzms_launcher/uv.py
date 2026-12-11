"""The runner: the only place that starts `uv`."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from collections.abc import Mapping, Sequence

from perutzms_launcher import system
from perutzms_launcher.errors import (
    TRY_AGAIN,
    LauncherError,
    UvError,
    UvNotFoundError,
    UvTimeoutError,
)

QUERY_TIMEOUT = 60.0
"""Timeout in seconds for calls that only read, such as `uv tool list`."""

INSTALL_TIMEOUT = 1200.0
"""Timeout in seconds for calls that install, which may download large packages."""

_GLOBAL_ARGUMENTS = ("--color", "never")
_NO_GIT_PROMPTS = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
_INSTALL_URL = "https://docs.astral.sh/uv/getting-started/installation/"
_OUTPUT_AFTER_KILL_TIMEOUT = 5.0

_logger = logging.getLogger(__name__)


def run_uv(
    arguments: Sequence[str],
    *,
    timeout: float,
    environment: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run `uv` with the given arguments and return its decoded output.

    `uv` runs without a console window, without input, and with `--color never`
    appended to the arguments. Git, which `uv` runs for git sources, may not ask
    for a sign-in: it uses only stored credentials, and fails at once without
    them. Its output is decoded as UTF-8, whatever the
    Python's default encoding is. Every call is logged with its exit code,
    duration and output.

    Args:
        arguments: Arguments after the `uv` executable, for example
            `["tool", "list"]`.
        timeout: Seconds after which `uv` is stopped, together with every
            process it started, such as git. Use `QUERY_TIMEOUT` or
            `INSTALL_TIMEOUT`.
        environment: Environment variables to set for this call only, for
            example `uv`'s settings. They replace variables of the same name
            in the launcher's environment, but cannot turn the sign-in prompts
            of git back on.

    Returns:
        The completed process, with the full argument list and the decoded
        standard output and error.

    Raises:
        TypeError: If `arguments` is a string.
        UvNotFoundError: If `uv` is not installed.
        UvTimeoutError: If `uv` exceeds the timeout.
        UvError: If `uv` cannot be started or exits with an error.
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
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, **(environment or {}), **_NO_GIT_PROMPTS},
            creationflags=system.hidden_process_flags(),
            **system.process_tree_options(),
        )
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

    with process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            system.kill_process_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=_OUTPUT_AFTER_KILL_TIMEOUT)
            except subprocess.TimeoutExpired:
                _logger.warning("A process started by uv still holds its output.")
                stdout, stderr = "", ""
            _log_call(command, None, time.monotonic() - start, stdout, stderr)
            raise UvTimeoutError(
                f"uv did not finish within {_describe_duration(timeout)} and was "
                f"stopped. {TRY_AGAIN}",
                command=command,
                returncode=None,
                stdout=stdout,
                stderr=stderr,
            ) from error

    _log_call(command, process.returncode, time.monotonic() - start, stdout, stderr)
    if process.returncode != 0:
        raise UvError(
            f"uv could not complete the task. {TRY_AGAIN}",
            command=command,
            returncode=process.returncode,
            stdout=stdout,
            stderr=stderr,
        )
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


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
