"""Git repositories: the only place that starts git.

`uv` runs git itself to install from a git source; this module covers what `uv`
cannot do, such as listing the tags of a repository. Git is found on the `PATH`,
as `uv` finds it.
"""

from __future__ import annotations

import re
import shutil
import subprocess

from perutzms_launcher import process
from perutzms_launcher.errors import TRY_AGAIN, UvError, UvTimeoutError

QUERY_TIMEOUT = 15.0
"""Timeout in seconds for git calls that only read from a repository.

A slow working connection (2 KB/s, 3 s latency) lists the tags of a repository
in up to about 10 seconds, while a connection that the network drops silently
may never end by itself."""

_DOWNLOAD_URL = "https://git-scm.com/downloads"
_TAG_PREFIX = "refs/tags/"

_MISSING = re.compile(r"Git executable not found")
_REPOSITORY_NOT_REACHABLE = re.compile(
    r"could not read Username for|fatal: repository '[^']*' not found"
    r"|Authentication failed for|Could not read from remote repository"
)
_TAG_NOT_FOUND = re.compile(r"couldn't find remote ref refs/tags/")
_NO_CONNECTION = re.compile(
    r"Could not resolve host|Could not resolve proxy|Failed to connect to"
    r"|Connection timed out"
)


def list_tags(url: str, *, name: str, verb: str) -> list[str]:
    """Return the names of the tags of a git repository, as the repository lists them.

    Runs `git ls-remote` without a console window and without sign-in prompts,
    so a private repository is reachable only with a sign-in stored on the
    computer.

    Args:
        url: Address of the repository.
        name: Name of the package that the tags are listed for, used in error
            messages.
        verb: What the failure prevents, used in error messages as
            "<name> could not be <verb>", for example `"installed"`.

    Returns:
        The tag names, such as `v0.4.0`, without the `refs/tags/` prefix.

    Raises:
        UvTimeoutError: If git does not finish within `QUERY_TIMEOUT`.
        UvError: If git is not installed, cannot be started, or fails, for
            example because the repository cannot be reached.
    """
    executable = shutil.which("git")
    command = [
        "git" if executable is None else executable,
        "ls-remote",
        "--tags",
        "--refs",
        url,
    ]
    if executable is None:
        raise UvError(
            _missing_message(name, verb),
            command=command,
            returncode=None,
            stdout="",
            stderr="",
        )
    try:
        result = process.run(command, timeout=QUERY_TIMEOUT)
    except OSError as error:
        raise UvError(
            f"{name} could not be {verb}, because the program Git could not be "
            f"started. Reinstall Git from {_DOWNLOAD_URL}, then try again.",
            command=command,
            returncode=None,
            stdout="",
            stderr="",
        ) from error
    except subprocess.TimeoutExpired as error:
        raise UvTimeoutError(
            f"{name} could not be {verb}, because its git repository did not answer "
            f"in time. {TRY_AGAIN}",
            command=command,
            returncode=None,
            stdout=error.output or "",
            stderr=error.stderr or "",
        ) from error
    if result.returncode != 0:
        raise UvError(
            failure_message(result.stderr, name, verb)
            or f"{name} could not be {verb}. {TRY_AGAIN}",
            command=command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    return _parse_tags(result.stdout)


def failure_message(stderr: str, name: str, verb: str) -> str | None:
    """Return the message for a known git failure, or None if there is none.

    Recognizes a missing git, a repository that cannot be reached, a missing
    connection and a missing tag, in the error output of git or of `uv`
    installing from a git source.

    Args:
        stderr: Standard error of git or `uv`.
        name: Name of the package, used in the message.
        verb: What the failure prevented, used in the message as
            "<name> could not be <verb>", for example `"installed"`.
    """
    if _MISSING.search(stderr):
        return _missing_message(name, verb)
    if _REPOSITORY_NOT_REACHABLE.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository could not be "
            "reached. Either the repository address in the definition is wrong, or "
            "the repository is private and Git on this computer has no sign-in for "
            "it. Check the address. For a private repository, ask the facility how "
            "to set up access, then try again."
        )
    if _NO_CONNECTION.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository could not be "
            "contacted. Check the internet connection, then try again."
        )
    if _TAG_NOT_FOUND.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository has no "
            "release tag with the name given in the definition. Check the field "
            "'tag' in the definition."
        )
    return None


def _missing_message(name: str, verb: str) -> str:
    return (
        f"{name} could not be {verb}, because it comes from a git repository "
        f"and the program Git is not installed. Install Git from "
        f"{_DOWNLOAD_URL}, then try again."
    )


def _parse_tags(stdout: str) -> list[str]:
    tags = []
    for line in stdout.splitlines():
        _, _, ref = line.partition("\t")
        if ref.startswith(_TAG_PREFIX) and not ref.endswith("^{}"):
            tags.append(ref.removeprefix(_TAG_PREFIX))
    return tags
