"""Public package metadata for perutzms-launcher."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION = "perutzms-launcher"
"""Name of the launcher's own package, which is also its name as a `uv` tool."""

TITLE = "PerutzMS Launcher"
"""Name of the launcher that users see, and the title of the strip's window."""

REPAIR_COMMAND = f"uv tool install --managed-python --force {DISTRIBUTION}"
"""Command that repairs an installation of the launcher."""

HELP_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher#readme"
"""The web page with the launcher's documentation and troubleshooting."""

try:
    __version__ = version(DISTRIBUTION)
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = ["DISTRIBUTION", "HELP_URL", "REPAIR_COMMAND", "TITLE", "__version__"]
