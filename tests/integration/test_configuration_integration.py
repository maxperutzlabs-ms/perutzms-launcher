"""Integration tests for downloading a default configuration."""

from __future__ import annotations

import pytest
from perutzms_launcher.configuration import download_default_configuration

RELEASED_FILE = (
    "https://raw.githubusercontent.com/maxperutzlabs-ms/perutzms-launcher/v0.1.0/src/perutzms_launcher/built_in.toml"
)


@pytest.mark.network
class TestDownloadDefaultConfiguration:
    def test_downloads_a_released_file(self) -> None:
        download = download_default_configuration(RELEASED_FILE)

        assert download.address == RELEASED_FILE
        assert b"[packages.rawtrace-qc]" in download.content
