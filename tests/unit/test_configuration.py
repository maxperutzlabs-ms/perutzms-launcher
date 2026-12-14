"""Unit tests for reading the default configuration and the user definition files."""

from __future__ import annotations

from pathlib import Path

import pytest
from perutzms_launcher.configuration import accepted_default_configuration_path, load_configuration

MY_TOOL = """
[packages.my-tool]
distribution = "my-tool"
source = "pypi"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
"""


@pytest.fixture
def user_definitions(user_config_directory: Path) -> Path:
    return user_config_directory / "definitions"


class TestLoadConfiguration:
    def test_shipped_default_configuration_is_valid_without_user_files(self) -> None:
        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        assert configuration.packages["rawtrace-qc"].applications["gui"].entry_point == "rawtrace-qc-gui"
        assert configuration.packages["xlsxpress"].applications["cli"].entry_point is None

    def test_skips_and_reports_invalid_user_file_while_others_override_default(self, user_definitions: Path) -> None:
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

    def test_accepted_default_configuration_replaces_shipped_one(self, user_definitions: Path) -> None:
        accepted_default_configuration_path().parent.mkdir(parents=True)
        accepted_default_configuration_path().write_text(MY_TOOL, encoding="utf-8")
        user_definitions.mkdir()
        (user_definitions / "hide.toml").write_text(
            "[packages.my-tool.applications.gui]\nvisible = false\n", encoding="utf-8"
        )

        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["my-tool"]
        assert configuration.packages["my-tool"].applications["gui"].visible is False

    def test_reports_invalid_accepted_default_configuration_and_uses_shipped_one(self) -> None:
        path = accepted_default_configuration_path()
        path.parent.mkdir(parents=True)
        path.write_text(MY_TOOL + 'field_of_a_newer_launcher = "x"\n', encoding="utf-8")

        configuration = load_configuration()

        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (path,)
