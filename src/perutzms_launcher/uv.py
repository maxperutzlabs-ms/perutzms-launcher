"""The runner: the only place that starts `uv`."""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from packaging.version import InvalidVersion, Version

from perutzms_launcher import process, system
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

NO_RETRIES = {"UV_HTTP_RETRIES": "0"}
"""Environment for calls that must fail within seconds without network."""

# Keep in sync with test-min-uv in .github/workflows/ci.yml.
MINIMUM_VERSION = "0.11.33"
"""The oldest version of `uv` that the launcher works with."""

INSTALL_URL = "https://docs.astral.sh/uv/getting-started/installation/"
"""Page that describes the ways to install and update `uv`."""

INSTALL_COMMAND = (
    'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'
)
"""Command that installs `uv` with its standalone installer, as in the README."""

_CHECK_TIMEOUT = 10.0
_GLOBAL_ARGUMENTS = ("--color", "never")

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
            f"computer. Install uv as described at {INSTALL_URL}, then start "
            "the launcher again."
        )
    command = [str(executable), *arguments, *_GLOBAL_ARGUMENTS]
    try:
        result = process.run(command, timeout=timeout, environment=environment)
    except OSError as error:
        raise UvError(
            f"The program uv at {executable} could not be started. Reinstall uv "
            f"as described at {INSTALL_URL}.",
            command=command,
            returncode=None,
            stdout="",
            stderr="",
        ) from error
    except subprocess.TimeoutExpired as error:
        raise UvTimeoutError(
            f"uv did not finish within {_describe_duration(timeout)} and was "
            f"stopped. {TRY_AGAIN}",
            command=command,
            returncode=None,
            stdout=error.output or "",
            stderr=error.stderr or "",
        ) from error
    if result.returncode != 0:
        message = (
            "The package index could not be reached. Check your network "
            "connection, then try again."
            if index_unreachable(result.stderr)
            else f"uv could not complete the task. {TRY_AGAIN}"
        )
        raise UvError(
            message,
            command=command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    return result


def index_unreachable(stderr: str) -> bool:
    """Return whether `uv`'s error output reports an unreachable package index.

    Args:
        stderr: Standard error of `uv`.
    """
    return "Failed to fetch:" in stderr and "client error (Connect)" in stderr


@dataclass(frozen=True)
class UvProblem:
    """A reason why the launcher cannot work with the installed `uv`."""

    message: str
    """Message for the user that says what is wrong."""

    advice: str
    """What the user can do about it. Introduces `command`."""

    command: str
    """PowerShell command that updates or installs `uv`."""


def find_uv_problem() -> UvProblem | None:
    """Check that `uv` is installed, answers and is not older than `MINIMUM_VERSION`.

    Waits about 10 seconds for `uv`. A `uv` that cannot be started, fails,
    exceeds the timeout or gives an unreadable version counts as not answering.

    Returns:
        The problem, or None if the launcher can work with the installed `uv`.
    """
    try:
        version = _read_version(timeout=_CHECK_TIMEOUT)
    except UvNotFoundError:
        return UvProblem(
            message=(
                "The launcher needs the program uv, which was not found on this "
                "computer."
            ),
            advice=(
                "To install uv, open PowerShell and run this command, then click "
                '"Check again":'
            ),
            command=INSTALL_COMMAND,
        )
    except UvError:
        version = None
    if version is None:
        return UvProblem(
            message=(
                "The launcher needs the program uv, which did not answer, so the "
                "launcher could not check its version."
            ),
            advice=(
                'Click "Check again" first. If that does not help, restart the '
                "computer. If uv still does not answer, install it again: open "
                'PowerShell and run this command, then click "Check again":'
            ),
            command=INSTALL_COMMAND,
        )
    if version < Version(MINIMUM_VERSION):
        return UvProblem(
            message=(
                f"The program uv must be updated: version {version} is installed, "
                f"but the launcher needs version {MINIMUM_VERSION} or newer."
            ),
            advice=(
                "To update uv, open PowerShell and run this command, then click "
                '"Check again":'
            ),
            command=_update_command(),
        )
    return None


def uv_version() -> str | None:
    """Return the version of the installed `uv`, such as `0.13.13`, or None."""
    try:
        version = _read_version(timeout=QUERY_TIMEOUT)
    except LauncherError:
        return None
    return None if version is None else str(version)


def _read_version(*, timeout: float) -> Version | None:
    result = run_uv(["--version"], timeout=timeout)
    parts = result.stdout.split()
    if len(parts) < 2 or parts[0] != "uv":
        return None
    try:
        return Version(parts[1])
    except InvalidVersion:
        return None


def _update_command() -> str:
    executable = system.find_uv()
    if executable is not None and system.is_installed_with_winget(executable):
        return "winget upgrade --id astral-sh.uv"
    return "uv self update"


def _describe_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:g} seconds"
    minutes = round(seconds / 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"
