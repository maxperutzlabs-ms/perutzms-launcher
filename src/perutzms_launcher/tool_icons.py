"""Downloading the icons of the tools and keeping them on this computer.

Each icon is a file in the folder `icons` inside the user configuration directory,
named after a hash of its address. So no record of the addresses is needed, and
applications with the same address share a file. Every check for updates downloads
the icons again, because a picture can change at the same address.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from pathlib import Path

from perutzms_launcher import system
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.download import download_file
from perutzms_launcher.errors import DownloadError
from perutzms_launcher.files import replace_file

_MINIMUM_SIZE = 128
_MAXIMUM_SIZE = 1024
_PNG_START = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"

_logger = logging.getLogger(__name__)


def download_icons(applications: Iterable[ApplicationDefinition]) -> bool:
    """Download the icons of applications for the light and the dark mode.

    An icon that cannot be downloaded, used or stored is logged and skipped, and
    the picture stored earlier for its address stays.

    Args:
        applications: The applications whose icons are downloaded.

    Returns:
        Whether a stored picture is new or has changed.
    """
    addresses = dict.fromkeys(
        address
        for application in applications
        for address in (application.icon, application.icon_dark)
        if address is not None
    )
    changed = [_download_icon(address) for address in addresses]
    return any(changed)


def icon_path(address: str) -> Path:
    """Return the path of the stored icon for an address.

    The file exists only once the icon has been downloaded.

    Args:
        address: The web address of the icon.
    """
    name = hashlib.sha256(address.encode()).hexdigest()
    return system.user_config_directory() / "icons" / f"{name}.png"


def _download_icon(address: str) -> bool:
    try:
        content = download_file(address)
    except DownloadError:
        return False
    if (problem := _find_picture_problem(content)) is not None:
        _logger.warning("Icon from %s not used: %s", address, problem)
        return False
    path = icon_path(address)
    try:
        if path.is_file() and path.read_bytes() == content:
            return False
        replace_file(path, content)
    except OSError:
        _logger.warning("Icon from %s not stored in %s", address, path, exc_info=True)
        return False
    return True


def _find_picture_problem(content: bytes) -> str | None:
    # A PNG starts with its signature and the IHDR chunk, whose first two fields are
    # the width and the height, 4 bytes each.
    size = content[len(_PNG_START) : len(_PNG_START) + 8]
    if not content.startswith(_PNG_START) or len(size) < 8:
        return "not a PNG picture"
    width, height = int.from_bytes(size[:4]), int.from_bytes(size[4:])
    if width != height or not _MINIMUM_SIZE <= width <= _MAXIMUM_SIZE:
        return (
            f"{width} x {height} pixels, but it must be square and "
            f"{_MINIMUM_SIZE} to {_MAXIMUM_SIZE} pixels wide"
        )
    return None
