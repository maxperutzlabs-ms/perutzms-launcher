"""Public package metadata for perutzms-launcher."""

from __future__ import annotations

from importlib.metadata import MetadataNotFound, PackageNotFoundError, version

DISTRIBUTION = "perutzms-launcher"
"""Name of the launcher's own package, which is also its name as a `uv` tool."""

TITLE = "PerutzMS Launcher"
"""Name of the launcher that users see, and the title of the strip's window."""

REPAIR_COMMAND = f"uv tool install --managed-python --force {DISTRIBUTION}"
"""Command that repairs an installation of the launcher."""

HELP_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher#readme"
"""The web page with the launcher's documentation and troubleshooting."""

REPORT_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher#report-a-problem"
"""The section of the documentation that says how to report a problem."""

ISSUES_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher/issues"
"""The web page where users report problems."""

PRIVATE_REPOSITORIES_URL = (
    "https://github.com/maxperutzlabs-ms/perutzms-launcher/blob/main/docs/"
    "configuration.md#private-repositories"
)
"""The section of the documentation that says how to set up a sign-in for git."""

UNKNOWN_VERSION = "0+unknown"
"""Version of a launcher that is not installed or whose installation is damaged."""

try:
    __version__ = version(DISTRIBUTION)
except PackageNotFoundError, MetadataNotFound, KeyError, UnicodeDecodeError:
    __version__ = UNKNOWN_VERSION

__all__ = [
    "DISTRIBUTION",
    "HELP_URL",
    "ISSUES_URL",
    "PRIVATE_REPOSITORIES_URL",
    "REPAIR_COMMAND",
    "REPORT_URL",
    "TITLE",
    "UNKNOWN_VERSION",
    "__version__",
]
