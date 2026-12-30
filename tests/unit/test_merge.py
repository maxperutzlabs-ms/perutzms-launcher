"""Unit tests for merging definition files by priority level."""

from __future__ import annotations

import copy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.definitions import DefinitionFile, Level, load_definition_file
from perutzms_launcher.merge import ChangeKind, ConfigurationChanges, describe_changes, merge_definitions

DEFAULT = DefinitionFile(
    path=Path("default.toml"),
    level=Level.DEFAULT,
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
                    "icon": "https://example.org/default.png",
                }
            },
        },
        "xlsxpress": {"distribution": "xlsxpress", "source": "pypi", "applications": {"cli": {"name": "XlsxPress"}}},
    },
)


def user_file(name: str, packages: dict[str, Any]) -> DefinitionFile:
    return DefinitionFile(path=Path(name), level=Level.USER, packages=packages)


def default_git_tool(**fields: str) -> DefinitionFile:
    tool: dict[str, Any] = {
        "distribution": "tool",
        "source": "git",
        "url": "https://example.org/tool",
        "applications": {"gui": {"name": "Tool"}},
        **fields,
    }
    return DefinitionFile(path=Path("default.toml"), level=Level.DEFAULT, packages={"tool": tool})


class TestMergeDefinitions:
    def test_higher_level_overrides_scalars_and_arrays_and_inherits_absent_fields(self) -> None:
        user = user_file(
            "user.toml",
            {
                "rawtrace-qc": {
                    "version": ">=0.3",
                    "extras": ["gui"],
                    "applications": {
                        "gui": {"name": "QC", "icon": "https://example.org/user.png"},
                        "cli": {"name": "QC CLI", "entry_point": "rawtrace-qc"},
                    },
                }
            },
        )

        configuration = merge_definitions([user, DEFAULT])

        package = configuration.packages["rawtrace-qc"]
        assert (package.distribution, package.extras, package.version) == (
            "rawtrace-qc",
            ("gui",),
            SpecifierSet(">=0.3"),
        )
        gui = package.applications["gui"]
        assert (gui.name, gui.entry_point, gui.description, gui.icon) == (
            "QC",
            "rawtrace-qc-gui",
            "QC reports",
            "https://example.org/user.png",
        )
        assert package.applications["cli"].entry_point == "rawtrace-qc"
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        assert configuration.problems == ()

    def test_hides_an_application_of_the_default_configuration_with_visible_alone(self) -> None:
        user = user_file("user.toml", {"rawtrace-qc": {"applications": {"gui": {"visible": False}}}})

        configuration = merge_definitions([DEFAULT, user])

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
                "the field 'name' of the application 'gui'",
            ),
        ],
        ids=["scalar", "array", "application-field"],
    )
    def test_ignores_files_at_same_level_that_set_different_values(
        self, first: dict[str, Any], second: dict[str, Any], field: str
    ) -> None:
        hide = user_file("c.toml", {"rawtrace-qc": {"applications": {"gui": {"visible": False}}}})
        files = [
            DEFAULT,
            user_file("a.toml", {"rawtrace-qc": first}),
            user_file("b.toml", {"rawtrace-qc": second}),
            hide,
        ]

        configuration = merge_definitions(files)

        assert configuration.packages == merge_definitions([DEFAULT]).packages
        (problem,) = configuration.problems
        assert problem.paths == (Path("a.toml"), Path("b.toml"), Path("c.toml"))
        assert field in str(problem)

    def test_leaves_out_package_without_default_definition_if_files_set_different_values(self) -> None:
        tool = {"distribution": "tool", "source": "pypi", "version": "<2", "applications": {"gui": {"name": "Tool"}}}
        files = [DEFAULT, user_file("a.toml", {"tool": tool}), user_file("b.toml", {"tool": {"version": "<3"}})]

        configuration = merge_definitions(files)

        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (Path("a.toml"), Path("b.toml"))

    @pytest.mark.parametrize(
        ("override", "expected"),
        [
            ({"tag": "v1.0.0"}, "'tag'"),
            ({"source": "git"}, "'source'"),
            ({"applications": {"extra": {}}}, "'user.toml'"),
        ],
        ids=["tag-for-pypi", "git-without-url", "empty-application"],
    )
    def test_ignores_override_that_contradicts_the_package(self, override: dict[str, Any], expected: str) -> None:
        configuration = merge_definitions([DEFAULT, user_file("user.toml", {"rawtrace-qc": override})])

        assert configuration.packages == merge_definitions([DEFAULT]).packages
        (problem,) = configuration.problems
        assert problem.paths == (Path("user.toml"),)
        assert expected in str(problem)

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
        files = [DEFAULT, user_file("a.toml", {"rawtrace-qc": first}), user_file("b.toml", {"rawtrace-qc": second})]

        configuration = merge_definitions(files)

        assert "rawtrace-qc" in configuration.packages
        assert configuration.problems == ()

    @pytest.mark.parametrize(
        ("default", "override", "expected"),
        [
            ({"version": "<2"}, {"tag": "v1.2.0"}, ("v1.2.0", None)),
            ({"tag": "v1.2.0"}, {"version": "<2"}, (None, SpecifierSet("<2"))),
        ],
        ids=["tag-replaces-version", "version-replaces-tag"],
    )
    def test_higher_level_switches_between_tag_and_version(
        self, default: dict[str, str], override: dict[str, Any], expected: tuple[Any, Any]
    ) -> None:
        configuration = merge_definitions([default_git_tool(**default), user_file("user.toml", {"tool": override})])

        package = configuration.packages["tool"]
        assert (package.tag, package.version) == expected
        assert configuration.problems == ()

    @pytest.mark.parametrize(
        ("user_files", "settings"),
        [
            (
                [user_file("a.toml", {"tool": {"tag": "v1.2.0"}}), user_file("b.toml", {"tool": {"version": "<2"}})],
                "'a.toml' ('tag'), 'b.toml' ('version')",
            ),
            ([user_file("a.toml", {"tool": {"tag": "v1.2.0", "version": "<2"}})], "'a.toml' ('tag', 'version')"),
        ],
        ids=["two-files", "one-file"],
    )
    def test_ignores_tag_and_version_at_same_level(self, user_files: list[DefinitionFile], settings: str) -> None:
        configuration = merge_definitions([default_git_tool(), *user_files])

        assert configuration.packages == merge_definitions([default_git_tool()]).packages
        (problem,) = configuration.problems
        assert problem.paths == tuple(file.path for file in user_files)
        assert settings in str(problem)
        assert "default configuration" not in str(problem)

    def test_leaves_out_packages_that_install_the_same_distribution(self) -> None:
        user = user_file(
            "user.toml",
            {"qc": {"distribution": "RawTrace_QC", "source": "pypi", "applications": {"gui": {"name": "QC"}}}},
        )

        configuration = merge_definitions([DEFAULT, user])

        assert list(configuration.packages) == ["xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (Path("default.toml"), Path("user.toml"))
        assert "the default configuration" in str(problem)

    def test_uses_package_that_a_higher_level_completes(self) -> None:
        partial = DefinitionFile(
            path=Path("default.toml"),
            level=Level.DEFAULT,
            packages={"tool": {"source": "pypi", "applications": {"gui": {"name": "Tool"}}}},
        )

        configuration = merge_definitions([partial, user_file("user.toml", {"tool": {"distribution": "tool"}})])

        assert configuration.packages["tool"].distribution == "tool"
        assert configuration.problems == ()

    def test_reports_incomplete_package_naming_every_contributing_file(self) -> None:
        partial = DefinitionFile(path=Path("default.toml"), level=Level.DEFAULT, packages={"tool": {"source": "git"}})

        configuration = merge_definitions([partial, user_file("user.toml", {"tool": {"distribution": "tool"}})])

        assert configuration.packages == {}
        (problem,) = configuration.problems
        assert problem.paths == (Path("default.toml"), Path("user.toml"))

    @pytest.mark.parametrize(
        "package_id", ["rawtrace_qc", "rawtrce-qc"], ids=["underscore-instead-of-hyphen", "typing-mistake"]
    )
    def test_names_the_similar_package_id_if_an_id_is_misspelled(self, package_id: str) -> None:
        user = user_file("user.toml", {package_id: {"applications": {"gui": {"visible": False}}}})

        configuration = merge_definitions([DEFAULT, user])

        assert configuration.packages == merge_definitions([DEFAULT]).packages
        (problem,) = configuration.problems
        assert problem.paths == (Path("user.toml"),)
        assert f"{package_id!r}" in str(problem)
        assert "Did you mean 'rawtrace-qc'?" in str(problem)

    @pytest.mark.parametrize(
        ("package_id", "package", "expected"),
        [
            ("my-tool", {"applications": {"gui": {"visible": False}}}, ["'distribution'", "spelling"]),
            ("rawtrace_qc", {"distribution": "my-tool", "applications": {"gui": {"name": "QC"}}}, ["'source'"]),
        ],
        ids=["no-similar-id", "only-another-field-missing"],
    )
    def test_names_the_missing_field_of_an_incomplete_package(
        self, package_id: str, package: dict[str, Any], expected: list[str]
    ) -> None:
        configuration = merge_definitions([DEFAULT, user_file("user.toml", {package_id: package})])

        (problem,) = configuration.problems
        assert all(text in str(problem) for text in expected)
        assert "Did you mean" not in str(problem)


def default_file(packages: dict[str, Any], cooldowns: dict[str, int] | None = None) -> DefinitionFile:
    return DefinitionFile(path=Path("default.toml"), level=Level.DEFAULT, packages=packages, cooldowns=cooldowns or {})


def with_qc_changes(change: Callable[[dict[str, Any]], object]) -> DefinitionFile:
    package = copy.deepcopy(DEFAULT.packages["rawtrace-qc"])
    change(package)
    return default_file({**DEFAULT.packages, "rawtrace-qc": package})


class TestDescribeChanges:
    def test_finds_no_change_in_comments_spelling_and_order(self, tmp_path: Path) -> None:
        in_use = tmp_path / "in-use.toml"
        in_use.write_text(
            '[packages.a]\ndistribution = "a"\nsource = "pypi"\nversion = ">=0.3, <0.4"\nextras = ["gui", "cli"]\n'
            '[packages.a.applications.gui]\nname = "A"\n'
            '[packages.b]\ndistribution = "b"\nsource = "pypi"\n[packages.b.applications.cli]\nname = "B"\n'
            "[cooldowns]\na = 1\nmy-library = 0\n",
            encoding="utf-8",
        )
        new = tmp_path / "new.toml"
        new.write_text(
            '# Comment\n[packages.b]\ndistribution = "b"\nsource = "pypi"\n[packages.b.applications.cli]\nname = "B"\n'
            '[packages.a]\ndistribution = "a"\nsource = "pypi"\nversion = "<0.4,>=0.3"\nextras = ["CLI", "gui"]\n'
            '[packages.a.applications.gui]\nname = "A"\n'
            "[cooldowns]\nMy_Library = 0\na = 1\n",
            encoding="utf-8",
        )

        changes = describe_changes(
            load_definition_file(in_use, Level.DEFAULT), load_definition_file(new, Level.DEFAULT)
        )

        assert changes == ConfigurationChanges(needs_confirmation=False, tools=())

    @pytest.mark.parametrize(
        ("change", "needs_confirmation", "tools", "values"),
        [
            (lambda package: package.update(version=">=0.4"), True, {"RawTrace QC"}, ['">=0.4"']),
            (lambda package: package.pop("extras"), True, {"RawTrace QC"}, ['["gui", "cli"]']),
            (
                lambda package: package["applications"]["gui"].update(entry_point="qc"),
                True,
                {"RawTrace QC"},
                ['"rawtrace-qc-gui"', '"qc"'],
            ),
            (
                lambda package: package["applications"].update(cli={"name": "QC CLI", "entry_point": "qc"}),
                True,
                {"QC CLI"},
                ['"qc"', '"rawtrace-qc"'],
            ),
            (lambda package: package["applications"].update(cli={"name": "QC CLI"}), False, {"QC CLI"}, ["no program"]),
            (
                lambda package: package["applications"]["gui"].update(
                    name="QC",
                    icon="https://example.org/light.png",
                    icon_dark="https://example.org/dark.png",
                    visible=False,
                ),
                False,
                {"RawTrace QC"},
                ['"QC"', '"https://example.org/light.png"', '"https://example.org/dark.png"', "false"],
            ),
        ],
        ids=[
            "field-added",
            "field-removed",
            "entry-point-changed",
            "application-with-entry-point",
            "application-without-entry-point",
            "display-fields",
        ],
    )
    def test_describes_changed_fields_with_their_values(
        self, change: Callable[[dict[str, Any]], object], needs_confirmation: bool, tools: set[str], values: list[str]
    ) -> None:
        changes = describe_changes(DEFAULT, with_qc_changes(change))

        assert changes.needs_confirmation is needs_confirmation
        assert {change.tool for change in changes.tools} == tools
        text = " ".join(change.text for change in changes.tools)
        assert all(value in text for value in values)

    def test_leaves_out_changes_without_confirmation_next_to_others(self) -> None:
        def change(package: dict[str, Any]) -> None:
            package["applications"]["gui"]["name"] = "XlsxPress"
            package["version"] = "<1"

        changes = describe_changes(DEFAULT, with_qc_changes(change))

        assert changes.needs_confirmation is True
        (changed,) = changes.tools
        assert changed.tool == "RawTrace QC"
        assert '"<1"' in changed.text

    @pytest.mark.parametrize(
        ("package", "values"),
        [
            (
                {
                    "distribution": "my-tool",
                    "source": "git",
                    "url": "https://example.org/my-tool",
                    "tag": "v1.2.0",
                    "applications": {"gui": {"name": "My Tool", "entry_point": "my-tool-gui"}, "cli": {"name": "CLI"}},
                },
                ['"my-tool"', '"https://example.org/my-tool"', '"v1.2.0"', '"my-tool-gui"', '"CLI"'],
            ),
            (
                {
                    "distribution": "my-tool",
                    "source": "pypi",
                    "extras": ["gui"],
                    "version": "<2",
                    "applications": {"gui": {"name": "My Tool"}},
                },
                ['"my-tool"', '["gui"]', '"<2"', "PyPI"],
            ),
        ],
        ids=["git", "pypi"],
    )
    def test_describes_what_a_new_package_installs(self, package: dict[str, Any], values: list[str]) -> None:
        changes = describe_changes(DEFAULT, default_file({**DEFAULT.packages, "my-tool": package}))

        assert changes.needs_confirmation is True
        (new,) = changes.tools
        assert new.kind is ChangeKind.NEW
        assert all(value in new.text for value in values)

    def test_describes_a_removed_package(self) -> None:
        changes = describe_changes(DEFAULT, default_file({"xlsxpress": DEFAULT.packages["xlsxpress"]}))

        assert changes.needs_confirmation is True
        (removed,) = changes.tools
        assert (removed.package, removed.kind) == ("rawtrace-qc", ChangeKind.REMOVED)

    def test_describes_a_removed_application_as_a_whole(self) -> None:
        in_use = with_qc_changes(
            lambda package: package["applications"].update(cli={"name": "QC CLI", "entry_point": "qc"})
        )

        changes = describe_changes(in_use, DEFAULT)

        assert changes.needs_confirmation is True
        (removed,) = changes.tools
        assert (removed.tool, removed.kind) == ("QC CLI", ChangeKind.REMOVED)
        assert '"rawtrace-qc"' in removed.text

    @pytest.mark.parametrize(
        ("old", "new"),
        [({}, {"my-library": 1}), ({"my-library": 1}, {"my-library": 0}), ({"my-library": 0}, {})],
        ids=["added", "changed", "removed"],
    )
    def test_every_change_of_a_cooldown_needs_confirmation(self, old: dict[str, int], new: dict[str, int]) -> None:
        changes = describe_changes(default_file(DEFAULT.packages, old), default_file(DEFAULT.packages, new))

        assert changes.needs_confirmation is True
        (change,) = changes.tools
        assert (change.tool, change.kind) == ("my-library", ChangeKind.CHANGED)

    @pytest.mark.parametrize(
        ("name", "expected"), [("my-library", "the general one"), ("perutzms-launcher", "default of 1 day")]
    )
    def test_removed_cooldown_names_the_one_that_applies_instead(self, name: str, expected: str) -> None:
        changes = describe_changes(default_file(DEFAULT.packages, {name: 3}), default_file(DEFAULT.packages, {}))

        (change,) = changes.tools
        assert expected in change.text

    def test_cooldown_of_a_listed_tool_belongs_to_the_tool(self) -> None:
        new_tool = {
            "distribution": "My_Tool",
            "source": "pypi",
            "applications": {"gui": {"name": "My\nTool", "entry_point": "my-tool"}},
        }
        packages = {**DEFAULT.packages, "mine": new_tool}

        changes = describe_changes(DEFAULT, default_file(packages, {"xlsxpress": 3, "my-tool": 1}))

        assert [(change.tool, change.package, change.kind) for change in changes.tools] == [
            ("My Tool", "mine", ChangeKind.NEW),
            ("XlsxPress", "xlsxpress", ChangeKind.CHANGED),
            ("My Tool", "mine", ChangeKind.NEW),
        ]

    def test_cooldown_of_a_replaced_distribution_names_that_package(self) -> None:
        in_use = default_file(DEFAULT.packages, {"rawtrace-qc": 1})
        new = with_qc_changes(lambda package: package.update(distribution="other-qc"))

        changes = describe_changes(in_use, default_file(new.packages, {"rawtrace-qc": 0}))

        assert [change.tool for change in changes.tools] == ["RawTrace QC", "rawtrace-qc"]
