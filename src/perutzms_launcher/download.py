"""Downloading small public files from the web."""

from __future__ import annotations

import http.client
import logging
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from perutzms_launcher.errors import DownloadError, DownloadProblem

_MAX_SIZE = 1_000_000
_TIMEOUT = 10

_logger = logging.getLogger(__name__)


def download_file(address: str) -> bytes:
    """Download a file of up to 1 MB.

    Each network operation may take 10 seconds. Failures are logged with the
    address, so it must not contain access tokens.

    Args:
        address: The `https` address of the file.

    Returns:
        The content of the file.

    Raises:
        DownloadError: If the download fails, if it ends at an address that is
            not `https`, or if the file is too large.
    """
    try:
        with urllib.request.urlopen(address, timeout=_TIMEOUT) as response:
            final_scheme = urlsplit(response.url).scheme
            content = response.read(_MAX_SIZE + 1)
    except (OSError, http.client.HTTPException) as error:
        _logger.warning("Not downloaded from %s: %r", address, error)
        not_found = isinstance(error, urllib.error.HTTPError) and error.code in {
            404,
            410,
        }
        raise DownloadError(
            address,
            DownloadProblem.NOT_FOUND if not_found else DownloadProblem.NO_CONNECTION,
        ) from error
    if final_scheme != "https":
        _logger.warning(
            "Download from %s not used: forwarded to a %r address",
            address,
            final_scheme,
        )
        raise DownloadError(address, DownloadProblem.NOT_HTTPS)
    if len(content) > _MAX_SIZE:
        _logger.warning(
            "Download from %s not used: larger than %d bytes", address, _MAX_SIZE
        )
        raise DownloadError(address, DownloadProblem.TOO_LARGE)
    return content
