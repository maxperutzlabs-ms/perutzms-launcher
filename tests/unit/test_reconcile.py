"""Unit tests for reconciling the configuration with the installed tools."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    Requirement,
    UrlRequirement,
)
from perutzms_launcher.merge import Configuration
from perutzms_launcher.reconcile import PackageState, Reconciliation, reconcile

GIT_URL = "https://example.org/lab/demo-tool"
APPLICATIONS = {
    "gui": ApplicationDefinition(
        id="gui",
        name="Demo",
        entry_point="demo-tool",
        description=None,
        visible=True,
        documentation=None,
        icon=None,
        icon_dark=None,
    )
}


def pypi_package(version: str | None = None, extras: tuple[str, ...] = ("gui",)) -> PackageDefinition:
    return PackageDefinition(
        id="demo",
        distribution="Demo_Tool",
        source=Source.PYPI,
        url=None,
        tag=None,
        extras=extras,
        version=None if version is None else SpecifierSet(version),
        applications=APPLICATIONS,
    )


def git_package(url: str = GIT_URL, tag: str | None = "v1.0", version: str | None = None) -> PackageDefinition:
    return PackageDefinition(
        id="demo",
        distribution="demo-tool",
        source=Source.GIT,
        url=url,
        tag=tag,
        extras=("gui",),
        version=None if version is None else SpecifierSet(version),
        applications=APPLICATIONS,
    )


def tool(name: str = "demo-tool", requirement: Requirement = None, extras: tuple[str, ...] = ("gui",)) -> InstalledTool:
    return InstalledTool(
        name=name,
        version="1.0",
        requirement=requirement,
        extras=extras,
        directory=Path("tools") / name,
        executables={name: Path("bin") / f"{name}.exe"},
    )


def reconcile_one(package: PackageDefinition, installed: InstalledTool) -> Reconciliation:
    configuration = Configuration(packages={package.id: package}, problems=(), cooldowns={})
    return reconcile(configuration, InstalledTools(tools={installed.name: installed}, broken=()))


class TestReconcile:
    def test_reports_broken_and_missing_packages_and_unreferenced_and_broken_tools_except_the_launcher(self) -> None:
        missing = replace(pypi_package(), id="missing", distribution="missing-tool")
        configuration = Configuration(packages={"demo": pypi_package(), "missing": missing}, problems=(), cooldowns={})
        others = [tool("pycowsay"), tool("perutzms-launcher")]
        broken = ("demo-tool", "cowsay", "perutzms-launcher")

        result = reconcile(configuration, InstalledTools(tools={t.name: t for t in others}, broken=broken))

        assert {package_id: (status.state, status.installed) for package_id, status in result.packages.items()} == {
            "demo": (PackageState.BROKEN, None),
            "missing": (PackageState.NOT_INSTALLED, None),
        }
        assert [t.name for t in result.unreferenced] == ["pycowsay"]
        assert result.broken == ("cowsay",)

    @pytest.mark.parametrize(
        ("package", "installed"),
        [
            (pypi_package(), tool()),
            (pypi_package(">=0.3, <0.4"), tool(requirement=SpecifierSet("<0.4,>=0.3"))),
            (pypi_package(extras=("GUI", "Cli_Tools")), tool(extras=("cli-tools", "gui"))),
            (git_package(), tool(requirement=GitRequirement(GIT_URL, "v1.0"))),
            (git_package(url="https://Example.org/lab/demo-tool"), tool(requirement=GitRequirement(GIT_URL, "v1.0"))),
            (
                git_package(url="ssh://git@Example.org/lab/demo-tool"),
                tool(requirement=GitRequirement("ssh://git@example.org/lab/demo-tool", "v1.0")),
            ),
            (git_package(tag=None), tool(requirement=GitRequirement(GIT_URL, "0.9"))),
            (git_package(tag=None, version="<1"), tool(requirement=GitRequirement(GIT_URL, "v0.9rc1"))),
        ],
        ids=[
            "pypi",
            "specifier-order",
            "extras-order-and-spelling",
            "git",
            "git-host-case",
            "git-ssh-host-case",
            "git-following-tags",
            "git-following-tags-pre-release",
        ],
    )
    def test_installed_as_configured(self, package: PackageDefinition, installed: InstalledTool) -> None:
        result = reconcile_one(package, installed)

        assert result.packages[package.id].state == PackageState.INSTALLED
        assert result.packages[package.id].installed is installed
        assert result.unreferenced == ()

    @pytest.mark.parametrize(
        ("package", "installed"),
        [
            (pypi_package(">=0.3"), tool()),
            (pypi_package(), tool(requirement=SpecifierSet("==1.0"))),
            (pypi_package(), tool(extras=())),
            (pypi_package(), tool(requirement=GitRequirement(GIT_URL, "v1.0"))),
            (pypi_package(), tool(requirement=UrlRequirement("file:///C:/Users/user/demo-tool"))),
            (git_package(), tool(requirement=GitRequirement(GIT_URL, "v0.9"))),
            (git_package(), tool(requirement=GitRequirement("https://example.org/other/demo-tool", "v1.0"))),
            (git_package(), tool()),
            (git_package(tag=None, version="<1"), tool(requirement=GitRequirement(GIT_URL, "v1.0"))),
            (git_package(tag=None), tool(requirement=GitRequirement(GIT_URL, "main"))),
            (git_package(tag=None), tool(requirement=GitRequirement(GIT_URL, None))),
        ],
        ids=[
            "constraint-added",
            "constraint-removed",
            "extras",
            "pypi-installed-from-git",
            "pypi-installed-from-file",
            "git-tag",
            "git-url",
            "git-installed-from-pypi",
            "git-following-tags-outside-constraint",
            "git-following-tags-branch",
            "git-following-tags-no-revision",
        ],
    )
    def test_installation_change(self, package: PackageDefinition, installed: InstalledTool) -> None:
        result = reconcile_one(package, installed)

        assert result.packages[package.id].state == PackageState.INSTALLATION_CHANGE
        assert result.packages[package.id].installed is installed
