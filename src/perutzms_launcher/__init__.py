"""Public package metadata for perutzms-launcher."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION = "perutzms-launcher"
"""Name of the launcher's own package, which is also its name as a `uv` tool."""

try:
    __version__ = version(DISTRIBUTION)
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = ["DISTRIBUTION", "__version__"]
