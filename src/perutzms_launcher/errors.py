"""Exception types for expected launcher failures that the user sees."""

from __future__ import annotations

from collections.abc import Iterable
from enum import Enum, auto
from pathlib import Path

from perutzms_launcher import REPORT_URL

TRY_AGAIN = f"Try again. If it fails again, report the problem: {REPORT_URL}"
"""Advice at the end of messages for failures without a known cause."""


class LauncherError(Exception):
    """Base class for expected launcher errors.

    The message of a launcher error is written for the user and is shown as it is,
    below a heading that says what did not work.
    """


class DefinitionError(LauncherError):
    """Raise when a definition file or a package defined in it is invalid.

    Also raised when the folder for the user definition files cannot be created.

    Args:
        message: Message for the user, which names the files or the folder.
        paths: Definition files, or the folder, that the error is about.

    Attributes:
        paths: Definition files, or the folder, that the error is about.
    """

    def __init__(self, message: str, *, paths: Iterable[Path]) -> None:
        self.paths = tuple(paths)
        super().__init__(message)


class DefaultConfigurationError(LauncherError):
    """Raise when a default configuration cannot be downloaded, used or saved.

    The configuration in use stays as it is.
    """


class DownloadProblem(Enum):
    """Why a download failed."""

    NOT_FOUND = auto()
    """There is no public file at the address."""
    NO_CONNECTION = auto()
    """The server could not be reached or did not send the file."""
    NOT_HTTPS = auto()
    """The address forwards to an address that is not `https`."""
    TOO_LARGE = auto()
    """The file is larger than the launcher allows."""


class DownloadError(LauncherError):
    """Raise when a file cannot be downloaded from the web.

    Args:
        address: The address of the file.
        problem: Why the download failed.

    Attributes:
        problem: Why the download failed.
    """

    def __init__(self, address: str, problem: DownloadProblem) -> None:
        self.problem = problem
        super().__init__(f"The file at {address!r} cannot be downloaded. {TRY_AGAIN}")


class SettingsError(LauncherError):
    """Raise when the settings of the launcher cannot be saved."""


class UvNotFoundError(LauncherError):
    """Raise when the `uv` program is not installed or cannot be found."""


class UvError(LauncherError):
    """Raise when a call of `uv` or git cannot start, times out or reports an error.

    Also raised when the output of `uv` cannot be read, when git, which the
    launcher runs itself for some tasks, is not installed, and when a git
    repository has no release tag that the definition allows. The output of the
    program is kept in the attributes and is not part of the message.

    Args:
        message: Message for the user.
        command: The arguments of the call, starting with the executable.
        returncode: Exit code of the program, or None if it did not exit by
            itself or did not start.
        stdout: Standard output of the program.
        stderr: Standard error of the program.

    Attributes:
        command: The arguments of the call, starting with the executable.
        returncode: Exit code of the program, or None if it did not exit by
            itself or did not start.
        stdout: Standard output of the program.
        stderr: Standard error of the program.
    """

    def __init__(
        self,
        message: str,
        *,
        command: Iterable[str],
        returncode: int | None,
        stdout: str,
        stderr: str,
    ) -> None:
        self.command = tuple(command)
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr
        super().__init__(message)


class UvTimeoutError(UvError):
    """Raise when a call of `uv` or git does not finish in time and is stopped."""


class UnreadableToolListError(UvError):
    """Raise when `uv tool list` succeeds, but its output cannot be read.

    The output in `stdout` may still name the programs of the tools; see
    `installed.find_programs()`.
    """


class ToolInUseError(LauncherError):
    """Raise when a tool is not changed because one of its programs is running."""


class AutostartError(LauncherError):
    """Raise when starting the launcher at sign-in cannot be turned on or off."""


class LaunchError(LauncherError):
    """Raise when an application cannot be started, or stops with an error soon after.

    Args:
        message: Message for the user.
        output_path: File with the output of the application, or None if it did
            not start or its output was not saved.

    Attributes:
        output_path: File with the output of the application, or None if it did
            not start or its output was not saved.
    """

    def __init__(self, message: str, *, output_path: Path | None) -> None:
        self.output_path = output_path
        super().__init__(message)
