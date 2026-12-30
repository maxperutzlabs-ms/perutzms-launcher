"""Unit tests for finding updates of the launcher, the configured packages and the default configuration."""

from __future__ import annotations

import sys
from dataclasses import replace
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.configuration import DownloadedConfiguration, accepted_default_configuration_path
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.errors import DefaultConfigurationError, UvError, UvNotFoundError, UvTimeoutError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    Requirement,
    UrlRequirement,
)
from perutzms_launcher.merge import ChangeKind, ConfigurationChanges, ToolChange
from perutzms_launcher.reconcile import PackageState, PackageStatus
from perutzms_launcher.updates import PackageUpdate, UpdateCheck, check_for_updates

COOLDOWNS = Cooldowns(general=7, packages={"demo-tool": 1})
ADDRESS = "https://example.org/default_configuration.toml"
CONTENT = b'[packages.demo]\nsource = "pypi"\n'

APPLICATIONS = {
    "app": ApplicationDefinition(
        id="app",
        name="App",
        entry_point=None,
        description=None,
        visible=True,
        documentation=None,
        icon=None,
        icon_dark=None,
    )
}


def package(
    id: str, source: Source = Source.PYPI, url: str | None = None, tag: str | None = None, version: str | None = None
) -> PackageDefinition:
    return PackageDefinition(
        id=id,
        distribution=id,
        source=source,
        url=url,
        tag=tag,
        extras=(),
        version=None if version is None else SpecifierSet(version),
        applications=APPLICATIONS,
    )


def tool(name: str, requirement: Requirement = None, version: str = "1.0", latest: str | None = None) -> InstalledTool:
    return InstalledTool(
        name=name,
        version=version,
        requirement=requirement,
        extras=(),
        directory=Path("tools") / name,
        executables={name: Path("bin") / f"{name}.exe"},
        latest=latest,
    )


def status(
    definition: PackageDefinition, installed: InstalledTool | None, state=PackageState.INSTALLED
) -> PackageStatus:
    return PackageStatus(package=definition, state=state, installed=installed)


def git_status(id: str, url: str, installed_tag: str = "v1.0", tag: str | None = None) -> PackageStatus:
    return status(package(id, Source.GIT, url, tag=tag), tool(id, GitRequirement(url, installed_tag)))


@pytest.fixture
def fake_outdated(monkeypatch: pytest.MonkeyPatch):
    """Replace `uv tool list --outdated` with the given tools, or an error."""

    def install(*tools: InstalledTool, error: Exception | None = None) -> None:
        def read_outdated_tools(cooldowns: Cooldowns) -> InstalledTools:
            assert cooldowns == COOLDOWNS
            if error is not None:
                raise error
            return InstalledTools(tools={t.name: t for t in tools}, broken=())

        monkeypatch.setattr("perutzms_launcher.updates.read_outdated_tools", read_outdated_tools)

    return install


@pytest.fixture
def fake_git(monkeypatch: pytest.MonkeyPatch) -> tuple[dict[str, str | Exception], list[str]]:
    """Replace the newest release tag with the tag or error per repository, and record the repositories asked."""
    repositories: dict[str, str | Exception] = {}
    asked: list[str] = []

    def find_release_tag(url: str, version: SpecifierSet | None, *, name: str, verb: str) -> str:
        asked.append(url)
        outcome = repositories[url]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("perutzms_launcher.git.find_release_tag", find_release_tag)
    return repositories, asked


def downloaded(*, is_new: bool = True, needs_confirmation: bool = False) -> DownloadedConfiguration:
    change = ToolChange("Demo", "demo", ChangeKind.CHANGED, "Changed.")
    return DownloadedConfiguration(
        ADDRESS, CONTENT, is_new, ConfigurationChanges(needs_confirmation, (change,) if is_new else ())
    )


@pytest.fixture(autouse=True)
def held_back(monkeypatch: pytest.MonkeyPatch) -> dict[str, bool | Exception]:
    """Replace the dry run of an update; set whether it is held back, or an error, by tool name."""
    outcomes: dict[str, bool | Exception] = {}

    def is_held_back(tool: InstalledTool, *, cooldowns: Cooldowns) -> bool:
        assert cooldowns == COOLDOWNS
        outcome = outcomes.get(tool.name, False)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("perutzms_launcher.updates.is_held_back", is_held_back)
    return outcomes


def uv_error(error_class: type[UvError] = UvError) -> UvError:
    return error_class("failed", command=["git"], returncode=None, stdout="", stderr="")


class TestCheckForUpdates:
    @pytest.mark.parametrize(
        ("version", "latest", "expected"),
        [(None, "2.0", "2.0"), (">=1", "2.0", "2.0"), ("<2", "2.0", None), (None, None, None)],
        ids=["no-constraint", "constraint-allows-latest", "constraint-excludes-latest", "up-to-date"],
    )
    def test_finds_the_version_that_upgrade_installs_for_pypi_packages(
        self, fake_outdated, version, latest, expected
    ) -> None:
        requirement = None if version is None else SpecifierSet(version)
        fake_outdated(*([] if latest is None else [tool("Demo_Tool", requirement, latest=latest)]))

        check = check_for_updates(
            [status(package("demo-tool", version=version), tool("Demo_Tool", requirement))], ADDRESS, COOLDOWNS
        )

        expected_updates = {} if expected is None else {"demo-tool": PackageUpdate(Source.PYPI, expected)}
        assert check == UpdateCheck(updates=expected_updates, failed=(), launcher=None, launcher_failed=False)

    @pytest.mark.parametrize("name", ["demo-tool", "perutzms-launcher"])
    @pytest.mark.parametrize("fails", [False, True], ids=["held-back", "check-fails"])
    def test_offers_no_update_that_is_held_back(
        self, fake_outdated, held_back, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name, fails
    ) -> None:
        monkeypatch.setattr(sys, "prefix", str(tmp_path))
        launcher = replace(tool("perutzms-launcher", latest="2.0"), directory=tmp_path)
        fake_outdated(tool("demo-tool", latest="2.0"), launcher)
        held_back[name] = uv_error() if fails else True

        check = check_for_updates([status(package("demo-tool"), tool("demo-tool"))], ADDRESS, COOLDOWNS)

        if name == "demo-tool":
            assert check == UpdateCheck({}, ("demo-tool",) if fails else (), launcher, False)
        else:
            assert check == UpdateCheck({"demo-tool": PackageUpdate(Source.PYPI, "2.0")}, (), None, fails)

    def test_finds_newer_release_tags(self, fake_outdated, fake_git) -> None:
        repositories, _ = fake_git
        repositories.update({"https://a.example/newer": "v1.1", "https://a.example/same": "v1.0"})
        newer = git_status("newer", "https://a.example/newer")
        same = git_status("same", "https://a.example/same")
        fake_outdated()

        check = check_for_updates([newer, same], ADDRESS, COOLDOWNS)

        assert check.updates == {"newer": PackageUpdate(Source.GIT, "v1.1")}
        assert check.failed == ()

    @pytest.mark.parametrize(
        "skipped",
        [
            status(package("absent"), None, PackageState.NOT_INSTALLED),
            status(package("changed"), tool("changed", latest="2.0"), PackageState.INSTALLATION_CHANGE),
            git_status("fixed", "https://a.example/fixed", tag="v1.0"),
        ],
        ids=["not-installed", "installation-change", "git-fixed-tag"],
    )
    def test_does_not_check_packages_without_update(self, fake_outdated, fake_git, skipped) -> None:
        fake_outdated(tool("changed", latest="2.0"))

        check = check_for_updates([skipped], ADDRESS, COOLDOWNS)

        assert (check.updates, check.failed, fake_git[1]) == ({}, (), [])

    def test_failed_uv_call_fails_launcher_and_pypi_packages_only(self, fake_outdated, fake_git) -> None:
        fake_outdated(error=uv_error())
        fake_git[0]["https://a.example/newer"] = "v2.0"

        check = check_for_updates(
            [status(package("pypi"), tool("pypi")), git_status("newer", "https://a.example/newer")], ADDRESS, COOLDOWNS
        )

        assert check == UpdateCheck(
            updates={"newer": PackageUpdate(Source.GIT, "v2.0")}, failed=("pypi",), launcher=None, launcher_failed=True
        )

    def test_failed_git_call_fails_its_package_and_a_timeout_the_rest_of_its_host(
        self, fake_outdated, fake_git
    ) -> None:
        repositories, asked = fake_git
        fake_outdated()
        repositories.update(
            {
                "https://a.example/private": uv_error(),
                "https://a.example/slow": uv_error(UvTimeoutError),
                "https://A.example/skipped": "v2.0",
                "https://b.example/other": "v2.0",
            }
        )

        check = check_for_updates([git_status(url.rsplit("/", 1)[1], url) for url in repositories], ADDRESS, COOLDOWNS)

        assert check.updates == {"other": PackageUpdate(Source.GIT, "v2.0")}
        assert check.failed == ("private", "slow", "skipped")
        assert "https://A.example/skipped" not in asked

    def test_finds_the_running_launcher_in_the_same_call(
        self, fake_outdated, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        launcher = replace(tool("perutzms-launcher", latest="2.0"), directory=tmp_path)
        monkeypatch.setattr(sys, "prefix", str(tmp_path))
        fake_outdated(launcher)

        assert check_for_updates([], ADDRESS, COOLDOWNS).launcher == launcher

    @pytest.mark.parametrize(
        ("download", "expected"),
        [
            (downloaded(is_new=False), UpdateCheck({}, (), None, True)),
            (
                downloaded(needs_confirmation=True),
                UpdateCheck({}, (), None, True, configuration=downloaded(needs_confirmation=True)),
            ),
            (downloaded(), UpdateCheck({}, (), None, True, configuration=downloaded())),
            (DefaultConfigurationError("failed"), UpdateCheck({}, (), None, True, configuration_failed=True)),
        ],
        ids=["same", "needs-confirmation", "needs-no-confirmation", "failed"],
    )
    def test_checks_the_default_configuration_also_without_uv(
        self, fake_outdated, default_configuration_download, download, expected
    ) -> None:
        fake_outdated(error=UvNotFoundError("uv is missing"))
        default_configuration_download["outcome"] = download

        check = check_for_updates([], ADDRESS, COOLDOWNS)

        assert check == expected
        assert not accepted_default_configuration_path().exists()


class TestPackageUpdate:
    @pytest.mark.parametrize(
        ("update", "installed", "expected"),
        [
            (PackageUpdate(Source.PYPI, "2.0"), tool("demo", version="1.0"), True),
            (PackageUpdate(Source.PYPI, "2.0"), tool("demo", version="2.0"), False),
            (PackageUpdate(Source.PYPI, "2.0"), tool("demo", SpecifierSet("<2")), False),
            (PackageUpdate(Source.PYPI, "2.0"), tool("demo", UrlRequirement("file:///C:/demo")), False),
            (PackageUpdate(Source.GIT, "v2.0"), tool("demo", GitRequirement("https://a.example/demo", "v1.0")), True),
            (PackageUpdate(Source.GIT, "v2.0"), tool("demo", GitRequirement("https://a.example/demo", "2.0.0")), False),
            (PackageUpdate(Source.GIT, "v2.0"), tool("demo", version="1.0"), False),
            (PackageUpdate(Source.PYPI, "2.0"), None, False),
        ],
        ids=[
            "pypi-older",
            "pypi-updated",
            "pypi-now-excluded",
            "pypi-now-from-folder",
            "git-older",
            "git-updated",
            "git-now-pypi",
            "gone",
        ],
    )
    def test_applies_while_the_installed_version_is_older(self, update, installed, expected) -> None:
        assert update.applies_to(installed) is expected
