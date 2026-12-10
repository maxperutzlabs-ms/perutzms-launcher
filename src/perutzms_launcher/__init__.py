"""Public package metadata for perutzms-launcher."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("perutzms-launcher")
except PackageNotFoundError:
    __version__ = "0+unknown"

__all__ = ["__version__"]
