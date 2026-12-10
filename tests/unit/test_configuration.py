"""Unit tests for reading the built-in and user definition files."""

from __future__ import annotations

from pathlib import Path

import pytest
from perutzms_launcher.configuration import load_configuration


@pytest.fixture
def user_definitions(user_config_directory: Path) -> Path:
    return user_config_directory / "definitions"


class TestLoadConfiguration:
    def test_built_in_configuration_is_valid_without_user_files(self) -> None:
        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        assert configuration.packages["rawtrace-qc"].applications["gui"].entry_point == "rawtrace-qc-gui"
        assert configuration.packages["xlsxpress"].applications["cli"].entry_point is None

    def test_skips_and_reports_invalid_user_file_while_others_override_built_in(self, user_definitions: Path) -> None:
        user_definitions.mkdir(parents=True)
        (user_definitions / "a-broken.toml").write_text("[packages.xlsxpress\n", encoding="utf-8")
        (user_definitions / "b-hide.toml").write_text(
            "[packages.rawtrace-qc.applications.gui]\nvisible = false\n", encoding="utf-8"
        )
        (user_definitions / "notes.txt").write_text("not a definition file", encoding="utf-8")

        configuration = load_configuration()

        assert configuration.packages["rawtrace-qc"].applications["gui"].visible is False
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (user_definitions / "a-broken.toml",)
