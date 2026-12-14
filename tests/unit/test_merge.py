"""Unit tests for merging definition files by priority level."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.definitions import DefinitionFile, Level
from perutzms_launcher.merge import merge_definitions

BUILT_IN = DefinitionFile(
    path=Path("built-in.toml"),
    level=Level.BUILT_IN,
    packages={
        "rawtrace-qc": {
            "distribution": "rawtrace-qc",
            "source": "pypi",
            "extras": ["gui", "cli"],
            "applications": {
                "gui": {
                    "entry_point": "rawtrace-qc-gui",
                    "name": "RawTrace QC",
                    "description": "QC reports",
                    "icon": "rawtrace-qc",
                }
            },
        },
        "xlsxpress": {"distribution": "xlsxpress", "source": "pypi", "applications": {"cli": {"name": "XlsxPress"}}},
    },
)


def user_file(name: str, packages: dict[str, Any]) -> DefinitionFile:
    return DefinitionFile(path=Path(name), level=Level.USER, packages=packages)


def built_in_git_tool(**fields: str) -> DefinitionFile:
    tool: dict[str, Any] = {
        "distribution": "tool",
        "source": "git",
        "url": "https://example.org/tool",
        "applications": {"gui": {"name": "Tool"}},
        **fields,
    }
    return DefinitionFile(path=Path("built-in.toml"), level=Level.BUILT_IN, packages={"tool": tool})


class TestMergeDefinitions:
    def test_higher_level_overrides_scalars_and_arrays_and_inherits_absent_fields(self) -> None:
        user = user_file(
            "user.toml",
            {
                "rawtrace-qc": {
                    "version": ">=0.3",
                    "extras": ["gui"],
                    "applications": {
                        "gui": {"name": "QC", "icon": "qc"},
                        "cli": {"name": "QC CLI", "entry_point": "rawtrace-qc"},
                    },
                }
            },
        )

        configuration = merge_definitions([user, BUILT_IN])

        package = configuration.packages["rawtrace-qc"]
        assert (package.distribution, package.extras, package.version) == (
            "rawtrace-qc",
            ("gui",),
            SpecifierSet(">=0.3"),
        )
        gui = package.applications["gui"]
        assert (gui.name, gui.entry_point, gui.description, gui.icon) == ("QC", "rawtrace-qc-gui", "QC reports", "qc")
        assert package.applications["cli"].entry_point == "rawtrace-qc"
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        assert configuration.problems == ()

    def test_hides_a_built_in_application_with_visible_alone(self) -> None:
        user = user_file("user.toml", {"rawtrace-qc": {"applications": {"gui": {"visible": False}}}})

        configuration = merge_definitions([BUILT_IN, user])

        gui = configuration.packages["rawtrace-qc"].applications["gui"]
        assert (gui.visible, gui.name) == (False, "RawTrace QC")

    @pytest.mark.parametrize(
        ("first", "second", "field"),
        [
            ({"version": ">=0.3"}, {"version": ">=0.4"}, "the field 'version'"),
            ({"extras": ["gui"]}, {"extras": ["cli"]}, "the field 'extras'"),
            (
                {"applications": {"gui": {"name": "QC"}}},
                {"applications": {"gui": {"name": "Raw QC"}}},
                "the field 'name' of its application 'gui'",
            ),
        ],
        ids=["scalar", "array", "application-field"],
    )
    def test_leaves_out_package_if_files_at_same_level_set_different_values(
        self, first: dict[str, Any], second: dict[str, Any], field: str
    ) -> None:
        files = [BUILT_IN, user_file("a.toml", {"rawtrace-qc": first}), user_file("b.toml", {"rawtrace-qc": second})]

        configuration = merge_definitions(files)

        assert list(configuration.packages) == ["xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (Path("a.toml"), Path("b.toml"))
        assert field in str(problem)
        assert "'a.toml'" in str(problem) and "'b.toml'" in str(problem)

    @pytest.mark.parametrize(
        ("first", "second"),
        [
            ({"applications": {"gui": {"visible": False}}}, {"applications": {"gui": {"visible": False}}}),
            ({"version": ">=0.3,<0.4"}, {"version": "<0.4, >=0.3"}),
            ({"extras": ["gui", "cli"]}, {"extras": ["CLI", "gui"]}),
        ],
        ids=["same", "version-order", "extras-order-and-case"],
    )
    def test_accepts_equal_or_equivalent_values_at_same_level(
        self, first: dict[str, Any], second: dict[str, Any]
    ) -> None:
        files = [BUILT_IN, user_file("a.toml", {"rawtrace-qc": first}), user_file("b.toml", {"rawtrace-qc": second})]

        configuration = merge_definitions(files)

        assert "rawtrace-qc" in configuration.packages
        assert configuration.problems == ()

    @pytest.mark.parametrize(
        ("built_in", "override", "expected"),
        [
            ({"version": "<2"}, {"tag": "v1.2.0"}, ("v1.2.0", None)),
            ({"tag": "v1.2.0"}, {"version": "<2"}, (None, SpecifierSet("<2"))),
        ],
        ids=["tag-replaces-version", "version-replaces-tag"],
    )
    def test_higher_level_switches_between_tag_and_version(
        self, built_in: dict[str, str], override: dict[str, Any], expected: tuple[Any, Any]
    ) -> None:
        configuration = merge_definitions([built_in_git_tool(**built_in), user_file("user.toml", {"tool": override})])

        package = configuration.packages["tool"]
        assert (package.tag, package.version) == expected
        assert configuration.problems == ()

    @pytest.mark.parametrize(
        "user_files",
        [
            [user_file("a.toml", {"tool": {"tag": "v1.2.0"}}), user_file("b.toml", {"tool": {"version": "<2"}})],
            [user_file("a.toml", {"tool": {"tag": "v1.2.0", "version": "<2"}})],
        ],
        ids=["two-files", "one-file"],
    )
    def test_leaves_out_package_with_tag_and_version_at_same_level(self, user_files: list[DefinitionFile]) -> None:
        configuration = merge_definitions([built_in_git_tool(), *user_files])

        assert configuration.packages == {}
        (problem,) = configuration.problems
        assert "'tag'" in str(problem) and "'version'" in str(problem)

    def test_leaves_out_packages_that_install_the_same_distribution(self) -> None:
        user = user_file(
            "user.toml",
            {"qc": {"distribution": "RawTrace_QC", "source": "pypi", "applications": {"gui": {"name": "QC"}}}},
        )

        configuration = merge_definitions([BUILT_IN, user])

        assert list(configuration.packages) == ["xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (Path("built-in.toml"), Path("user.toml"))
        assert "the built-in configuration" in str(problem)

    def test_reports_incomplete_package_naming_every_contributing_file(self) -> None:
        user = user_file("user.toml", {"rawtrace-qc": {"source": "git"}})

        configuration = merge_definitions([BUILT_IN, user])

        assert list(configuration.packages) == ["xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (Path("built-in.toml"), Path("user.toml"))
