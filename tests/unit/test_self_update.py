"""Unit tests for finding a newer version of the launcher."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    Requirement,
    UrlRequirement,
)
from perutzms_launcher.self_update import find_update


def launcher_tool(directory: Path, requirement: Requirement = None, latest: str | None = "0.3.0") -> InstalledTool:
    return InstalledTool(
        name="perutzms-launcher",
        version="0.2.0",
        requirement=requirement,
        extras=(),
        directory=directory,
        executables={"perutzms-launcher": directory.parent / "bin" / "perutzms-launcher.exe"},
        latest=latest,
    )


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "tools" / "perutzms-launcher"
    directory.mkdir(parents=True)
    monkeypatch.setattr(sys, "prefix", str(directory))
    return directory


@pytest.fixture
def fake_outdated(monkeypatch: pytest.MonkeyPatch):
    def install(*tools: InstalledTool) -> None:
        def read_installed_tools(*, outdated: bool = False) -> InstalledTools:
            assert outdated
            return InstalledTools(tools={t.name: t for t in tools}, broken=())

        monkeypatch.setattr("perutzms_launcher.self_update.read_installed_tools", read_installed_tools)

    return install


class TestFindUpdate:
    def test_returns_installed_launcher_with_newer_version(self, environment, fake_outdated) -> None:
        tool = launcher_tool(environment)
        fake_outdated(tool)

        assert find_update() == tool

    def test_returns_none_when_launcher_is_up_to_date_or_not_installed(self, environment, fake_outdated) -> None:
        fake_outdated()

        assert find_update() is None

    def test_returns_none_when_latest_version_is_unknown(self, environment, fake_outdated) -> None:
        fake_outdated(launcher_tool(environment, latest=None))

        assert find_update() is None

    def test_returns_none_when_running_launcher_is_another_copy(self, environment, fake_outdated) -> None:
        other = environment.parent / "other"
        other.mkdir()
        fake_outdated(launcher_tool(other))

        assert find_update() is None

    @pytest.mark.parametrize(
        "requirement",
        [
            SpecifierSet("<0.3"),
            GitRequirement("https://github.com/maxperutzlabs-ms/perutzms-launcher", "v0.2.0"),
            UrlRequirement("file:///C:/Users/user/perutzms-launcher"),
        ],
        ids=["version-constraint", "git", "folder"],
    )
    def test_returns_none_when_upgrade_would_not_install_newer_version(
        self, environment, fake_outdated, requirement
    ) -> None:
        fake_outdated(launcher_tool(environment, requirement))

        assert find_update() is None
