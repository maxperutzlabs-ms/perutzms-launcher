"""The launcher's changelog, which tells users what an update changes."""

from __future__ import annotations

import re

from packaging.version import InvalidVersion, Version

from perutzms_launcher.download import download_file

CHANGELOG_ADDRESS = (
    "https://raw.githubusercontent.com/maxperutzlabs-ms/perutzms-launcher/main/"
    "CHANGELOG.md"
)
"""The address of the current changelog, which has the entries of every version."""

RELEASES_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher/releases"
"""The web page with all releases of the launcher and their changes."""

_ENTRY_START = re.compile(r"^(?=## )", re.MULTILINE)
_VERSION_HEADING = re.compile(r"## \[([^\]]+)\]")


def download_new_entries(running: str, offered: str) -> str:
    """Download the changelog and return the entries that an update brings.

    Args:
        running: The version of the launcher before the update.
        offered: The version that the update installs.

    Returns:
        The entries as Markdown, as `select_entries()` returns them.

    Raises:
        DownloadError: If the changelog cannot be downloaded.
    """
    changelog = download_file(CHANGELOG_ADDRESS).decode("utf-8", errors="replace")
    return select_entries(changelog, running, offered)


def select_entries(changelog: str, running: str, offered: str) -> str:
    """Return the changelog entries of the versions that an update brings.

    An entry starts with a heading such as `## [0.3.0] - 2026-12-14`. Entries
    without a readable version in the heading, such as `## [Unreleased]`, are
    left out.

    Args:
        changelog: The changelog as Markdown.
        running: The version before the update, whose entry is left out.
        offered: The version after the update, whose entry is included.

    Returns:
        The entries with their headings as Markdown, newest version first, or
        `''` if there are none.
    """
    after, up_to = Version(running), Version(offered)
    entries: list[tuple[Version, str]] = []
    for section in _ENTRY_START.split(changelog):
        heading = _VERSION_HEADING.match(section)
        if heading is None:
            continue
        try:
            version = Version(heading[1])
        except InvalidVersion:
            continue
        if after < version <= up_to:
            entries.append((version, section.strip()))
    entries.sort(key=lambda entry: entry[0], reverse=True)
    return "\n\n".join(text for _, text in entries)
