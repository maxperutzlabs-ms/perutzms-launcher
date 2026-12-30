"""Unit tests for loading definition files and building package definitions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.definitions import DefinitionFile, Level, Source, build_package, load_definition_file
from perutzms_launcher.errors import DefinitionError

VALID_FILE = """
[packages.rawtrace-qc]
distribution = "rawtrace-qc"
source = "pypi"
extras = ["gui"]
version = ">=0.3, <0.4"

[packages.rawtrace-qc.applications.gui]
entry_point = "rawtrace-qc-gui"
name = "RawTrace QC"
description = "Interactive reports from mass spectrometry raw files"
documentation = "https://github.com/maxperutzlabs-ms/rawtrace-qc"
icon = "rawtrace-qc"

[packages.xlsxpress]
distribution = "xlsxpress"
source = "git"
url = "ssh://git@github.com/maxperutzlabs-ms/xlsxpress.git"
tag = "v0.4.0"

[packages.xlsxpress.applications.cli]
name = "xlsxpress"
visible = false

[packages.my-tool]
distribution = "my-tool"
source = "git"
url = "https://example.org/lab/my-tool"
version = "<2"

[packages.my-tool.applications.gui]
name = "My Tool"
"""

PYPI_PACKAGE = {"distribution": "demo-tool", "source": "pypi", "applications": {"app": {"name": "Demo"}}}
GIT_PACKAGE = {**PYPI_PACKAGE, "source": "git", "url": "https://example.org/demo.git", "tag": "v1.0"}


def write_definition_file(tmp_path: Path, text: str, encoding: str = "utf-8") -> Path:
    path = tmp_path / "definitions.toml"
    path.write_text(text, encoding=encoding)
    return path


class TestLoadDefinitionFile:
    @pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
    def test_loads_and_builds_pypi_and_git_packages(self, tmp_path: Path, encoding: str) -> None:
        path = write_definition_file(tmp_path, VALID_FILE, encoding)

        loaded = load_definition_file(path, Level.USER)
        packages = {key: build_package(key, fields, [loaded]) for key, fields in loaded.packages.items()}

        rawtrace = packages["rawtrace-qc"]
        assert (rawtrace.source, rawtrace.extras, rawtrace.version) == (
            Source.PYPI,
            ("gui",),
            SpecifierSet("<0.4,>=0.3"),
        )
        assert (rawtrace.url, rawtrace.tag) == (None, None)
        gui = rawtrace.applications["gui"]
        assert (gui.entry_point, gui.name, gui.visible) == (
            "rawtrace-qc-gui",
            "RawTrace QC",
            True,
        )
        xlsxpress = packages["xlsxpress"]
        assert (xlsxpress.source, xlsxpress.url, xlsxpress.tag, xlsxpress.version) == (
            Source.GIT,
            "ssh://git@github.com/maxperutzlabs-ms/xlsxpress.git",
            "v0.4.0",
            None,
        )
        my_tool = packages["my-tool"]
        assert (my_tool.tag, my_tool.version) == (None, SpecifierSet("<2"))
        cli = xlsxpress.applications["cli"]
        assert (cli.entry_point, cli.description, cli.visible, cli.documentation, cli.icon) == (
            None,
            None,
            False,
            None,
            None,
        )

    def test_accepts_a_package_that_sets_only_some_fields(self, tmp_path: Path) -> None:
        path = write_definition_file(tmp_path, "[packages.rawtrace-qc.applications.gui]\nvisible = false\n")

        loaded = load_definition_file(path, Level.USER)

        assert loaded.packages == {"rawtrace-qc": {"applications": {"gui": {"visible": False}}}}

    @pytest.mark.parametrize(
        ("text", "key"),
        [
            ("[packages.p]\ndistribution = 'not a name'", "distribution"),
            ("[packages.p]\nsource = 'conda'", "source"),
            ("[packages.p]\nurl = 'http://example.org/repo.git'", "url"),
            ("[packages.p]\nurl = 'file:///C:/repo'", "url"),
            ("[packages.p]\nurl = 'https://[github.com/org/repo'", "url"),
            ("[packages.p]\nurl = 'https://github.com/org/repo#readme'", "url"),
            ("[packages.p]\nurl = 'https://user:token@github.com/org/repo'", "url"),
            ("[packages.p]\nurl = 'https://token@github.com/org/repo'", "url"),
            ("[packages.p]\nurl = 'ssh://git@example.org:222222/org/repo'", "url"),
            ("[packages.p]\ntag = 'v1 0'", "tag"),
            ("[packages.p]\ntag = 'v1#0'", "tag"),
            ("[packages.p]\nextras = 'gui'", "extras"),
            ("[packages.p]\nextras = ['g ui']", "extras"),
            ("[packages.p]\nversion = '>=0.3,<'", "version"),
            ("[packages.p]\napplications = ['gui']", "applications"),
            ("[packages.p.applications.a]\nentry_point = 'bin/tool'", "entry_point"),
            ("[packages.p.applications.a]\nentry_point = 'tool --gui'", "entry_point"),
            ("[packages.p.applications.a]\nentry_point = '..\\\\tool'", "entry_point"),
            ("[packages.p.applications.a]\nname = ''", "name"),
            ("[packages.p.applications.a]\nvisible = 'no'", "visible"),
            ("[packages.p.applications.a]\ndocumentation = 'file:///C:/docs.html'", "documentation"),
            ("[packages.p.applications.a]\ndocumentation = 'https://[x'", "documentation"),
            ("[packages.p.applications.a]\nicon = 'icons/tool.svg'", "icon"),
            ("[packages.p.applications.a]\nicon = 'my icon'", "icon"),
            ("[packages.p.applications.a]\nicon = 'http://example.org/icon.png'", "icon"),
            ("[packages.p.applications.a]\nicon = 'https://example.org/icon.png?token=1'", "icon"),
            ("[packages.p.applications.a]\nicon_dark = 'rawtrace-qc'", "icon_dark"),
            ("[packages.p.applications.a]\nicon_dark = 1", "icon_dark"),
        ],
    )
    def test_raises_on_invalid_field_value(self, tmp_path: Path, text: str, key: str) -> None:
        path = write_definition_file(tmp_path, text)

        with pytest.raises(DefinitionError, match=f"'{key}' must") as error_info:
            load_definition_file(path, Level.USER)

        assert error_info.value.paths == (path,)

    @pytest.mark.parametrize("entry_point", ["my-tool.exe", "my-tool.EXE"])
    def test_names_the_entry_point_to_write_without_exe(self, tmp_path: Path, entry_point: str) -> None:
        path = write_definition_file(tmp_path, f"[packages.p.applications.a]\nentry_point = '{entry_point}'")

        with pytest.raises(DefinitionError, match="write 'my-tool'"):
            load_definition_file(path, Level.USER)

    def test_names_the_right_form_of_an_ssh_address_with_a_colon_before_the_path(self, tmp_path: Path) -> None:
        path = write_definition_file(tmp_path, "[packages.p]\nurl = 'ssh://git@github.com:org/repo.git'")

        with pytest.raises(DefinitionError, match="write 'ssh://git@github.com/org/repo.git'"):
            load_definition_file(path, Level.USER)

    def test_accepts_an_ssh_address_with_a_port(self, tmp_path: Path) -> None:
        path = write_definition_file(tmp_path, "[packages.p]\nurl = 'ssh://git@example.org:2222/org/repo'")

        assert load_definition_file(path, Level.USER).packages["p"]["url"] == "ssh://git@example.org:2222/org/repo"

    @pytest.mark.parametrize(
        "text", ["unknown = 1", "[packages.p]\nvisibile = false", "[packages.p.applications.a]\nvisibile = false"]
    )
    def test_raises_on_unknown_field(self, tmp_path: Path, text: str) -> None:
        path = write_definition_file(tmp_path, text)

        with pytest.raises(DefinitionError, match="is unknown") as error_info:
            load_definition_file(path, Level.USER)

        assert error_info.value.paths == (path,)

    def test_reads_cooldowns_by_canonical_name(self, tmp_path: Path) -> None:
        path = write_definition_file(tmp_path, "[cooldowns]\nRawTrace_QC = 1\nmy-library = 0\n")

        assert load_definition_file(path, Level.DEFAULT).cooldowns == {"rawtrace-qc": 1, "my-library": 0}

    @pytest.mark.parametrize(
        "text",
        [
            "cooldowns = 3",
            "[cooldowns]\n'no name' = 3",
            "[cooldowns]\nxlsxpress = -1",
            "[cooldowns]\nxlsxpress = 100",
            "[cooldowns]\nxlsxpress = true",
            "[cooldowns]\nrawtrace-qc = 1\nRawTrace_QC = 1",
        ],
        ids=["not-a-table", "invalid-name", "negative", "too-long", "boolean", "two-spellings"],
    )
    def test_raises_on_invalid_cooldowns(self, tmp_path: Path, text: str) -> None:
        path = write_definition_file(tmp_path, text)

        with pytest.raises(DefinitionError) as error_info:
            load_definition_file(path, Level.DEFAULT)

        assert error_info.value.paths == (path,)

    def test_raises_on_cooldowns_in_user_file_and_points_to_the_settings(self, tmp_path: Path) -> None:
        path = write_definition_file(tmp_path, "[cooldowns]\nxlsxpress = 1\n")

        with pytest.raises(DefinitionError, match="settings"):
            load_definition_file(path, Level.USER)

    @pytest.mark.parametrize(
        "content",
        [b"[packages.p\n", b"[packages.p.applications.a]\nname = '\xe4'\n", None],
        ids=["syntax-error", "not-utf8", "missing-file"],
    )
    def test_raises_naming_the_file_if_it_cannot_be_read_or_parsed(self, tmp_path: Path, content: bytes | None) -> None:
        path = tmp_path / "definitions.toml"
        if content is not None:
            path.write_bytes(content)

        with pytest.raises(DefinitionError) as error_info:
            load_definition_file(path, Level.USER)

        assert error_info.value.paths == (path,)
        assert str(path) in str(error_info.value)


class TestBuildPackage:
    @pytest.mark.parametrize(
        ("icons", "light", "dark"),
        [
            (
                {"icon": "https://example.org/light.png", "icon_dark": "https://example.org/dark.png"},
                "https://example.org/light.png",
                "https://example.org/dark.png",
            ),
            (
                {"icon": "https://example.org/light.png"},
                "https://example.org/light.png",
                "https://example.org/light.png",
            ),
            (
                {"icon": "demo", "icon_dark": "https://example.org/dark.png"},
                "https://example.org/dark.png",
                "https://example.org/dark.png",
            ),
            ({"icon": "demo"}, None, None),
        ],
        ids=["both", "only-light", "name-and-dark", "only-name"],
    )
    def test_uses_a_single_icon_address_for_both_modes(
        self, tmp_path: Path, icons: dict[str, str], light: str | None, dark: str | None
    ) -> None:
        lines = "".join(f"{key} = '{value}'\n" for key, value in icons.items())
        path = write_definition_file(tmp_path, f"[packages.p.applications.app]\nname = 'Demo'\n{lines}")
        loaded = load_definition_file(path, Level.USER)

        package = build_package("p", {**PYPI_PACKAGE, **loaded.packages["p"]}, [loaded])

        application = package.applications["app"]
        assert (application.icon, application.icon_dark) == (light, dark)

    @pytest.mark.parametrize(
        "fields",
        [
            {key: value for key, value in PYPI_PACKAGE.items() if key != "distribution"},
            {key: value for key, value in PYPI_PACKAGE.items() if key != "source"},
            {key: value for key, value in GIT_PACKAGE.items() if key != "url"},
            {**GIT_PACKAGE, "version": ">=1"},
            {**PYPI_PACKAGE, "tag": "v1.0"},
            {**PYPI_PACKAGE, "url": "https://example.org/demo.git"},
            {**PYPI_PACKAGE, "applications": {}},
            {**PYPI_PACKAGE, "applications": {"app": {"entry_point": "demo"}}},
        ],
    )
    def test_raises_naming_all_files_if_package_is_incomplete(self, fields: dict[str, Any]) -> None:
        files = [
            DefinitionFile(Path("default.toml"), Level.DEFAULT, {}),
            DefinitionFile(Path("user.toml"), Level.USER, {}),
        ]

        with pytest.raises(DefinitionError) as error_info:
            build_package("demo", fields, files)

        assert error_info.value.paths == (Path("default.toml"), Path("user.toml"))
        assert "the default configuration" in str(error_info.value)
        assert "'user.toml'" in str(error_info.value)
