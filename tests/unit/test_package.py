"""Unit tests for the package foundation."""

from perutzms_launcher import __version__


class TestPackage:
    def test_package_exposes_a_version(self) -> None:
        assert __version__
