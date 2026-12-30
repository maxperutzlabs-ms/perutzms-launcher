"""Unit tests for reading the installed tools from recorded `uv tool list` output."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.errors import UnreadableToolListError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    Requirement,
    UrlRequirement,
    find_programs,
    read_installed_tools,
    read_outdated_tools,
)

COOLDOWNS = Cooldowns(general=7, packages={"pycowsay": 1})
RECORDINGS = Path(__file__).parents[1] / "data" / "uv-0.13.13"


def recorded(case: str) -> tuple[str, str]:
    outputs = []
    for stream in ("stdout", "stderr"):
        path = RECORDINGS / f"tool-list-{case}.{stream}"
        outputs.append(path.read_text(encoding="utf-8") if path.exists() else "")
    return outputs[0], outputs[1]


@pytest.fixture
def fake_uv(monkeypatch: pytest.MonkeyPatch):
    def install(stdout: str, stderr: str = "", version: str = "uv 0.13.13 (f213d1e48 2026-12-04)\n") -> list[list[str]]:
        calls: list[list[str]] = []

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            calls.append(list(arguments))
            if list(arguments) == ["--version"]:
                return subprocess.CompletedProcess(["uv", *arguments], 0, version, "")
            return subprocess.CompletedProcess(["uv", *arguments], 0, stdout, stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)
        return calls

    return install


class TestReadInstalledTools:
    def test_reads_pypi_install_with_constraint_and_file_install(self, fake_uv) -> None:
        fake_uv(*recorded("pypi-and-file"))

        installed = read_installed_tools()

        assert list(installed.tools) == ["demo-tool", "pycowsay"]
        pycowsay = installed.tools["pycowsay"]
        assert (pycowsay.version, pycowsay.requirement, pycowsay.extras) == (
            "0.0.0.2",
            SpecifierSet(">=0.0.0.1, <1"),
            ("gui", "cli"),
        )
        assert pycowsay.directory == Path(r"C:\Users\user\AppData\Local\Temp\uv rec\tools\pycowsay")
        assert pycowsay.executables == {"pycowsay": Path(r"C:\Users\user\AppData\Local\Temp\uv rec\bin\pycowsay.exe")}
        assert installed.tools["demo-tool"].requirement == UrlRequirement(
            "file:///C:/Users/user/AppData/Local/Temp/uv%20rec/local%20pkg"
        )
        assert installed.broken == ()

    def test_reads_latest_version_of_outdated_tools(self, fake_uv) -> None:
        calls = fake_uv(*recorded("outdated"))

        tool = read_outdated_tools(COOLDOWNS).tools["pycowsay"]

        assert calls[0][-5:] == ["--outdated", *COOLDOWNS.arguments()]
        assert (tool.version, tool.requirement, tool.extras, tool.latest) == (
            "0.0.0.1",
            SpecifierSet("<0.0.0.2"),
            ("gui",),
            "0.0.0.2",
        )
        assert tool.upgrade_version is None

    def test_disables_retries_only_for_outdated(self, monkeypatch: pytest.MonkeyPatch) -> None:
        environments = []

        def run_uv(arguments: Sequence[str], **options: object) -> subprocess.CompletedProcess[str]:
            environments.append(options.get("environment"))
            return subprocess.CompletedProcess(["uv", *arguments], 0, "", "")

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        read_installed_tools()
        read_outdated_tools(COOLDOWNS)

        assert environments == [None, {"UV_HTTP_RETRIES": "0"}]

    def test_reads_git_install_with_extras(self, fake_uv) -> None:
        fake_uv(*recorded("git"))

        tool = read_installed_tools().tools["pycowsay"]

        assert tool.requirement == GitRequirement(
            "https://github.com/cs01/pycowsay", "b24b4d0fcf57f5d928c6c6811df8aebce0ba119a"
        )
        assert tool.extras == ("gui",)

    def test_reads_no_tools(self, fake_uv) -> None:
        fake_uv(*recorded("none"))

        installed = read_installed_tools()

        assert (installed.tools, installed.broken) == ({}, ())

    @pytest.mark.parametrize(
        ("recording", "tools", "broken"),
        [
            ("broken", ["pycowsay"], ("cowsay", "demo-tool")),
            ("no-python", [], ("pycowsay",)),
            ("no-metadata", [], ("pycowsay",)),
        ],
    )
    def test_reports_broken_tools_without_failing(self, fake_uv, recording, tools, broken) -> None:
        fake_uv(*recorded(recording))

        installed = read_installed_tools()

        assert list(installed.tools) == tools
        assert installed.broken == broken

    def test_reads_paths_with_parentheses_from_the_end_of_the_line(self, fake_uv) -> None:
        fake_uv("tool v1.0 (C:\\Users\\A (Lab)\\tools\\tool)\n- tool (C:\\Users\\A (Lab)\\bin\\tool.exe)\n")

        tool = read_installed_tools().tools["tool"]

        assert tool.requirement is None
        assert tool.directory == Path(r"C:\Users\A (Lab)\tools\tool")
        assert tool.executables == {"tool": Path(r"C:\Users\A (Lab)\bin\tool.exe")}

    def test_reads_git_requirement_without_revision(self, fake_uv) -> None:
        fake_uv("tool v1.0 [required:  git+ssh://git@example.org/lab/tool] (C:\\tools\\tool)\n")

        tool = read_installed_tools().tools["tool"]

        assert tool.requirement == GitRequirement("ssh://git@example.org/lab/tool", None)

    @pytest.mark.parametrize(
        "line",
        [
            "pycowsay 0.0.0.2 {new format}",
            "tool v1.0 [required: ???] (C:\\tools\\tool)",
            "tool v1.0 [source: pypi] (C:\\tools\\tool)",
            "tool v1.0 [editable] (C:\\tools\\tool)",
        ],
        ids=["unknown-line", "invalid-requirement", "unknown-annotation", "annotation-without-value"],
    )
    @pytest.mark.parametrize(
        ("version_output", "expected_version"),
        [("uv 0.99.0 (abc 2027-01-01)\n", "0.99.0"), ("", "unknown")],
    )
    def test_raises_error_naming_the_uv_version_on_unreadable_output(
        self, fake_uv, line, version_output, expected_version, caplog: pytest.LogCaptureFixture
    ) -> None:
        fake_uv(line + "\n", version=version_output)
        caplog.set_level("ERROR", logger="perutzms_launcher.installed")

        with pytest.raises(UnreadableToolListError, match=expected_version) as error_info:
            read_installed_tools()

        assert "github.com/maxperutzlabs-ms/perutzms-launcher/issues" in str(error_info.value)
        command = "uv tool install --managed-python --upgrade perutzms-launcher"
        assert command in str(error_info.value)
        assert error_info.value.stdout == line + "\n"
        assert f"  stdout:\n    {line}" in caplog.records[-1].getMessage()


class TestFindPrograms:
    def test_reads_names_and_programs_and_skips_everything_else(self) -> None:
        output = (
            "2 tools installed\n"
            "- stray (C:\\bin\\stray.exe) [new]\n"
            "demo-tool@1.0 {new format}\n"
            "- other (C:\\bin\\other.exe)\n"
            "pycowsay 0.0.0.2 {new format}\n"
            "  python 3.15\n"
            "- pycowsay-gui (C:\\bin\\pycowsay-gui.exe) [new]\n"
            "- pycowsay (C:\\Users\\A (Lab)\\bin\\pycowsay.exe)\n"
            "library v1.0\n"
        )

        assert find_programs(output) == {
            "demo-tool@1.0": {"other": Path(r"C:\bin\other.exe")},
            "pycowsay": {"pycowsay": Path(r"C:\Users\A (Lab)\bin\pycowsay.exe")},
        }


class TestInstalledTool:
    @pytest.mark.parametrize(
        ("requirement", "expected"),
        [
            (None, "6.0"),
            (SpecifierSet(">=6.0"), "6.0"),
            (GitRequirement("https://example.org/lab/tool", "v6.0"), "v6.0"),
            (GitRequirement("https://example.org/lab/tool", "main"), "6.0"),
            (GitRequirement("https://example.org/lab/tool", "b24b4d0fcf57f5d928c6c6811df8aebce0ba119a"), "6.0"),
            (GitRequirement("https://example.org/lab/tool", None), "6.0"),
        ],
        ids=["pypi", "pypi-constrained", "git-release-tag", "git-branch", "git-commit", "git-no-revision"],
    )
    def test_display_version_uses_release_tag_for_git_tools(self, requirement: Requirement, expected: str) -> None:
        installed = InstalledTool("tool", "6.0", requirement, (), Path("tools/tool"), {})

        assert installed.display_version == expected
