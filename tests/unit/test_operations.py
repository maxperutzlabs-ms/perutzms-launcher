"""Unit tests for installing, reinstalling, uninstalling and upgrading packages."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher import operations
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.errors import UvError, UvTimeoutError

RECORDINGS = Path(__file__).parents[1] / "data" / "uv-0.13.13"
APPLICATIONS = {
    "gui": ApplicationDefinition(
        id="gui", name="Demo", entry_point="demo-tool", description=None, visible=True, documentation=None, icon=None
    )
}
GIT_URL = "https://example.org/lab/demo-tool"


def package(
    source: Source = Source.PYPI,
    extras: tuple[str, ...] = (),
    version: str | None = None,
    url: str | None = None,
    tag: str | None = None,
) -> PackageDefinition:
    return PackageDefinition(
        id="demo",
        distribution="demo-tool",
        source=source,
        url=url,
        tag=tag,
        extras=extras,
        version=None if version is None else SpecifierSet(version),
        applications=APPLICATIONS,
    )


GIT_PACKAGE = package(Source.GIT, url=GIT_URL, tag="v1.0")


@pytest.fixture
def uv_calls(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    calls: list[list[str]] = []

    def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(arguments))
        return subprocess.CompletedProcess(["uv", *arguments], 0, "", "")

    monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)
    return calls


@pytest.fixture
def failing_uv(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def fail(stderr: str, error_class: type[UvError] = UvError, returncode: int | None = 2) -> None:
        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            raise error_class("generic", command=["uv", *arguments], returncode=returncode, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

    return fail


class TestCommands:
    @pytest.mark.parametrize(
        ("definition", "requirement"),
        [
            (package(), "demo-tool"),
            (package(extras=("gui", "Cli_X"), version=">=0.3, <0.4"), "demo-tool[gui,Cli_X]<0.4,>=0.3"),
            (
                package(Source.GIT, extras=("gui",), url=GIT_URL, tag="v1.0"),
                "demo-tool[gui] @ git+https://example.org/lab/demo-tool@v1.0",
            ),
        ],
    )
    def test_install_and_reinstall_use_managed_python(
        self, uv_calls: list[list[str]], definition: PackageDefinition, requirement: str
    ) -> None:
        operations.install(definition)
        operations.reinstall(definition)

        assert uv_calls == [
            ["tool", "install", "--managed-python", requirement],
            ["tool", "install", "--managed-python", "--reinstall", requirement],
        ]

    def test_uninstall_and_upgrade_use_the_tool_name(self, uv_calls: list[list[str]]) -> None:
        operations.uninstall("pycowsay")
        operations.upgrade("pycowsay")

        assert uv_calls == [["tool", "uninstall", "pycowsay"], ["tool", "upgrade", "pycowsay"]]


class TestFailures:
    @pytest.mark.parametrize(
        ("recording", "operation", "hint"),
        [
            ("install-git-git-missing", lambda: operations.install(GIT_PACKAGE), "Install Git"),
            ("install-git-no-credentials", lambda: operations.install(GIT_PACKAGE), "could not be reached"),
            ("install-git-repository-not-found", lambda: operations.install(GIT_PACKAGE), "could not be reached"),
            ("install-git-tag-not-found", lambda: operations.install(GIT_PACKAGE), "'tag'"),
            ("uninstall-running", lambda: operations.uninstall("demo-tool"), "in use"),
        ],
    )
    def test_recognises_known_failures(
        self, failing_uv: Callable[..., None], recording: str, operation: Callable[[], None], hint: str
    ) -> None:
        stderr = (RECORDINGS / f"{recording}.stderr").read_text(encoding="utf-8")
        failing_uv(stderr)

        with pytest.raises(UvError) as error_info:
            operation()

        assert hint in str(error_info.value)
        assert error_info.value.stderr == stderr

    @pytest.mark.parametrize(
        ("error_class", "returncode", "hint"), [(UvError, 2, "Try again"), (UvTimeoutError, None, "in time")]
    )
    def test_names_the_package_in_other_failures(
        self, failing_uv: Callable[..., None], error_class: type[UvError], returncode: int | None, hint: str
    ) -> None:
        failing_uv("error: something unexpected", error_class, returncode)

        with pytest.raises(error_class) as error_info:
            operations.upgrade("demo-tool")

        assert "demo-tool" in str(error_info.value)
        assert hint in str(error_info.value)
        assert "something unexpected" not in str(error_info.value)
