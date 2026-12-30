"""Integration tests for installing and removing packages with the real uv."""

from __future__ import annotations

import sys

import pytest
from perutzms_launcher import operations
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.installed import read_installed_tools

APPLICATIONS = {
    "cowsay": ApplicationDefinition(
        id="cowsay",
        name="Cowsay",
        entry_point="pycowsay",
        description=None,
        visible=True,
        documentation=None,
        icon=None,
    )
}


def pycowsay(extras: tuple[str, ...] = ()) -> PackageDefinition:
    return PackageDefinition(
        id="pycowsay",
        distribution="pycowsay",
        source=Source.PYPI,
        url=None,
        tag=None,
        extras=extras,
        version=None,
        applications=APPLICATIONS,
    )


@pytest.mark.network
class TestPackageLifecycle:
    def test_installs_reinstalls_upgrades_and_uninstalls_a_package(self) -> None:
        operations.install(pycowsay())
        assert "pycowsay" in read_installed_tools().tools["pycowsay"].executables

        operations.reinstall(pycowsay(extras=("gui",)), executables=())
        assert read_installed_tools().tools["pycowsay"].extras == ("gui",)

        operations.upgrade("pycowsay", executables=())
        operations.uninstall("pycowsay", executables=())
        assert "pycowsay" not in read_installed_tools().tools

    def test_repairs_a_package_without_its_python(self) -> None:
        operations.install(pycowsay())
        directory = read_installed_tools().tools["pycowsay"].directory
        python = directory / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        python.unlink()
        assert read_installed_tools().broken == ("pycowsay",)

        operations.repair(pycowsay())

        installed = read_installed_tools()
        assert (list(installed.tools), installed.broken) == (["pycowsay"], ())
        operations.uninstall("pycowsay", executables=())
