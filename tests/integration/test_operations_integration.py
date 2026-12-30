"""Integration tests for installing and removing packages with the real uv."""

from __future__ import annotations

import sys
from dataclasses import replace
from datetime import UTC, datetime

import pytest
from perutzms_launcher import operations
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.errors import UvError
from perutzms_launcher.installed import read_installed_tools

COOLDOWNS = Cooldowns(general=7, packages={"pycowsay": 1})
NO_COOLDOWN = Cooldowns(general=0, packages={})
ONLY_BEFORE_2023 = Cooldowns(
    general=0, packages={"pycowsay": (datetime.now(UTC) - datetime(2023, 1, 1, tzinfo=UTC)).days}
)
APPLICATIONS = {
    "cowsay": ApplicationDefinition(
        id="cowsay",
        name="Cowsay",
        entry_point="pycowsay",
        description=None,
        visible=True,
        documentation=None,
        icon=None,
        icon_dark=None,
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
        operations.install(pycowsay(), cooldowns=COOLDOWNS)
        assert "pycowsay" in read_installed_tools().tools["pycowsay"].executables

        operations.reinstall(pycowsay(extras=("gui",)), cooldowns=COOLDOWNS, executables=())
        assert read_installed_tools().tools["pycowsay"].extras == ("gui",)

        operations.upgrade("pycowsay", cooldowns=COOLDOWNS, executables=())
        operations.uninstall("pycowsay", executables=())
        assert "pycowsay" not in read_installed_tools().tools

    def test_finds_held_back_version_and_update_ends_a_cooldown_that_no_longer_applies(self) -> None:
        operations.install(pycowsay(), cooldowns=ONLY_BEFORE_2023)
        tool = read_installed_tools().tools["pycowsay"]
        assert tool.version == "0.0.0.1"
        assert operations.is_held_back(replace(tool, latest="0.0.0.2"), cooldowns=ONLY_BEFORE_2023)
        assert not operations.is_held_back(replace(tool, latest="0.0.0.2"), cooldowns=NO_COOLDOWN)

        operations.update(pycowsay(), cooldowns=NO_COOLDOWN, executables=())

        assert read_installed_tools().tools["pycowsay"].version == "0.0.0.2"
        operations.uninstall("pycowsay", executables=())

    def test_repairs_a_package_without_its_python(self) -> None:
        operations.install(pycowsay(), cooldowns=COOLDOWNS)
        directory = read_installed_tools().tools["pycowsay"].directory
        python = directory / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        python.unlink()
        assert read_installed_tools().broken == ("pycowsay",)

        operations.repair(pycowsay(), cooldowns=COOLDOWNS)

        installed = read_installed_tools()
        assert (list(installed.tools), installed.broken) == (["pycowsay"], ())
        operations.uninstall("pycowsay", executables=())

    @pytest.mark.skipif(sys.platform != "win32", reason="an open file blocks a reinstallation only on Windows")
    def test_reinstall_repairs_a_package_that_a_failed_reinstall_left_damaged(self) -> None:
        operations.install(pycowsay(), cooldowns=ONLY_BEFORE_2023)
        directory = read_installed_tools().tools["pycowsay"].directory
        module = directory / "Lib/site-packages/pycowsay/__init__.py"
        with module.open(), pytest.raises(UvError, match="in use"):
            operations.reinstall(pycowsay(), cooldowns=NO_COOLDOWN, executables=())
        with pytest.raises(UvError, match="Reinstall"):
            operations.update(pycowsay(), cooldowns=NO_COOLDOWN, executables=())

        operations.reinstall(pycowsay(), cooldowns=NO_COOLDOWN, executables=())

        assert read_installed_tools().tools["pycowsay"].version == "0.0.0.2"
        operations.uninstall("pycowsay", executables=())
