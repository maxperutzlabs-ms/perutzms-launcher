"""Git repositories: the only place that starts git.

`uv` runs git itself to install from a git source; this module covers what `uv`
cannot do, such as listing the tags of a repository. Git is found on the `PATH`,
as `uv` finds it.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from collections.abc import Iterable

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

from perutzms_launcher import PRIVATE_REPOSITORIES_URL, process
from perutzms_launcher.errors import TRY_AGAIN, UvError, UvTimeoutError

QUERY_TIMEOUT = 15.0
"""Timeout in seconds for git calls that only read from a repository.

A slow working connection (2 KB/s, 3 s latency) lists the tags of a repository
in up to about 10 seconds, while a connection that the network drops silently
may never end by itself."""

DOWNLOAD_URL = "https://git-scm.com/downloads"
"""The web page from which users install git."""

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
    return _parse_tags(_ls_remote(url, name, verb).stdout)


def find_release_tag(
    url: str, version: SpecifierSet | None, *, name: str, verb: str
) -> str:
    """Return the newest release tag of a git repository that a constraint allows.

    Lists the tags like `list_tags()` and picks one like `newest_release_tag()`.

    Args:
        url: Address of the repository.
        version: Version constraint that the tag must satisfy, or None to allow
            every version.
        name: Name of the package, used in error messages.
        verb: What the failure prevents, used in error messages as
            "<name> could not be <verb>", for example `"installed"`.

    Returns:
        The tag name as the repository lists it, such as `v0.4.0`.

    Raises:
        UvTimeoutError: If git does not finish within `QUERY_TIMEOUT`.
        UvError: If git is not installed, cannot be started, or fails.
        UvError: If no tag of the repository is a release tag that the
            constraint allows.
    """
    result = _ls_remote(url, name, verb)
    tag = newest_release_tag(_parse_tags(result.stdout), version)
    if tag is None:
        raise UvError(
            f"{name} could not be {verb}, because its git repository has no release "
            "tag that matches the definition. A release tag is a version number, "
            "such as 'v1.2.0'. Check the fields 'url' and 'version' in the "
            "definition.",
            command=result.args,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
    return tag


def newest_release_tag(tags: Iterable[str], version: SpecifierSet | None) -> str | None:
    """Return the newest release tag that a version constraint allows.

    A release tag is a tag that is a version number, with or without a leading
    `v`, such as `v0.4.0` or `26.1`. Pre-releases count only if the constraint
    names one, or if no final release is allowed.

    Args:
        tags: Tag names, as the repository lists them.
        version: Version constraint, or None to allow every version.

    Returns:
        The tag name as listed, not normalized, or None if no tag qualifies.
    """
    versions: dict[Version, str] = {}
    for tag in tags:
        if (parsed := _release_version(tag)) is not None:
            versions.setdefault(parsed, tag)
    allowed = list((version or SpecifierSet()).filter(versions))
    return versions[max(allowed)] if allowed else None


def is_release_tag(tag: str, version: SpecifierSet | None) -> bool:
    """Return whether a tag is a release tag that a version constraint allows.

    Pre-releases count, unlike in `newest_release_tag()`, since without the
    other tags of the repository a pre-release may be the newest it has.

    Args:
        tag: Tag name.
        version: Version constraint, or None to allow every version.
    """
    parsed = _release_version(tag)
    return parsed is not None and (version or SpecifierSet()).contains(
        parsed, prereleases=True
    )


def is_newer_tag(tag: str, installed_tag: str | None) -> bool:
    """Return whether a release tag is a newer version than an installed tag.

    Tags are compared as versions, so `v1.0` and `1.0.0` are the same version.

    Args:
        tag: Release tag.
        installed_tag: Installed tag, or None if there is none. A tag that is
            not a version number counts as older than every release tag.
    """
    new = _release_version(tag)
    old = None if installed_tag is None else _release_version(installed_tag)
    return old is None or (new is not None and new > old)


def _release_version(tag: str) -> Version | None:
    try:
        return Version(tag)
    except InvalidVersion:
        return None


def _ls_remote(url: str, name: str, verb: str) -> subprocess.CompletedProcess[str]:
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
            f"started. Reinstall Git from {DOWNLOAD_URL}, then try again.",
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
    return result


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
            "it. Check the address. For a private repository, set up the sign-in as "
            f"described at {PRIVATE_REPOSITORIES_URL}, then try again."
        )
    if _NO_CONNECTION.search(stderr):
        return (
            f"{name} could not be {verb}, because its git repository could not be "
            "contacted. Check your network connection and whether the repository's "
            "server is reachable, then try again."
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
        f"{DOWNLOAD_URL}, then try again."
    )


def _parse_tags(stdout: str) -> list[str]:
    tags = []
    for line in stdout.splitlines():
        _, _, ref = line.partition("\t")
        if ref.startswith(_TAG_PREFIX) and not ref.endswith("^{}"):
            tags.append(ref.removeprefix(_TAG_PREFIX))
    return tags
