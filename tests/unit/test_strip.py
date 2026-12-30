"""Unit tests for deriving the strip from the configuration and the installed tools."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest
from perutzms_launcher.configuration import DownloadedConfiguration
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import Source
from perutzms_launcher.errors import ToolInUseError, UnreadableToolListError, UvError, UvNotFoundError
from perutzms_launcher.installed import GitRequirement, InstalledTool, InstalledTools, Requirement
from perutzms_launcher.merge import ChangeKind, ConfigurationChanges, ToolChange
from perutzms_launcher.reconcile import PackageState
from perutzms_launcher.strip import (
    Action,
    Badge,
    StripState,
    UpdateNotice,
    check_status,
    known_updates,
    refresh,
    run_operation,
    update_notice,
    update_packages,
    with_known_programs,
    with_updates,
    without_cooldown_updates,
)
from perutzms_launcher.updates import PackageUpdate, UpdateCheck

DEMO_DEFINITION = """
[packages.demo]
distribution = "demo-tool"
source = "pypi"
extras = ["gui"]

[packages.demo.applications.gui]
name = "Demo"
entry_point = "demo-tool"
documentation = "https://example.org/demo"

[packages.demo.applications.cli]
name = "Demo CLI"

[packages.demo.applications.hidden]
name = "Hidden"
entry_point = "demo-hidden"
visible = false
"""

GIT_URL = "https://example.org/lab/demo-tool"
COOLDOWNS = Cooldowns(general=7, packages={"demo-tool": 1})


def tool(name: str, extras: tuple[str, ...] = ("gui",), requirement: Requirement = None) -> InstalledTool:
    return InstalledTool(
        name=name,
        version="1.0",
        requirement=requirement,
        extras=extras,
        directory=Path("tools") / name,
        executables={name: Path("bin") / f"{name}.exe"},
    )


@pytest.fixture(autouse=True)
def demo_definition(user_config_directory: Path) -> None:
    definitions = user_config_directory / "definitions"
    definitions.mkdir(parents=True)
    (definitions / "demo.toml").write_text(DEMO_DEFINITION, encoding="utf-8")


@pytest.fixture
def program_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create the programs of `tool()`, whose paths are relative, and return their folder."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "bin"
    folder.mkdir()
    for name in ("demo-tool", "rawtrace-qc"):
        (folder / f"{name}.exe").touch()
    return folder


@pytest.fixture
def git_definition(user_config_directory: Path):
    def write(tag: str | None) -> None:
        text = DEMO_DEFINITION.replace('source = "pypi"', f'source = "git"\nurl = "{GIT_URL}"')
        if tag is not None:
            text = text.replace(
                "[packages.demo.applications.gui]", f'tag = "{tag}"\n\n[packages.demo.applications.gui]'
            )
        (user_config_directory / "definitions" / "demo.toml").write_text(text, encoding="utf-8")

    return write


@pytest.fixture
def fake_installed(monkeypatch: pytest.MonkeyPatch):
    def install(*tools: InstalledTool, broken: tuple[str, ...] = (), error: Exception | None = None) -> None:
        def read_installed_tools() -> InstalledTools:
            if error is not None:
                raise error
            return InstalledTools(tools={t.name: t for t in tools}, broken=broken)

        monkeypatch.setattr("perutzms_launcher.strip.read_installed_tools", read_installed_tools)

    return install


def demo_applications(state: StripState) -> dict[str, tuple[PackageState | None, Action, tuple[Action, ...]]]:
    return {
        app.application.id: (app.state, app.click, app.actions)
        for app in state.applications
        if app.package.id == "demo"
    }


class TestStripApplication:
    @pytest.mark.parametrize(
        ("installed", "broken", "error", "badge", "operation"),
        [
            ((tool("demo-tool"),), (), None, Badge.UPDATE, Action.UPDATE),
            ((), (), None, Badge.NOT_INSTALLED, Action.INSTALL),
            ((tool("demo-tool", extras=()),), (), None, Badge.INSTALLATION_CHANGE, Action.REINSTALL),
            ((), ("demo-tool",), None, Badge.BROKEN, Action.REINSTALL),
            ((), (), UvNotFoundError("uv is missing"), Badge.UNKNOWN, None),
        ],
    )
    def test_an_update_shows_only_on_a_tool_installed_as_defined(
        self, fake_installed, installed, broken, error, badge, operation
    ) -> None:
        fake_installed(*installed, broken=broken, error=error)

        state = with_updates(refresh(), {"demo": PackageUpdate(Source.PYPI, "2.0")})

        shown = {(app.badge, app.suggested_operation) for app in state.applications if app.package.id == "demo"}
        assert shown == {(badge, operation)}

    def test_installed_tool_without_an_update_has_no_badge_and_suggests_nothing(self, fake_installed) -> None:
        fake_installed(tool("demo-tool"))

        demo = [app for app in refresh().applications if app.package.id == "demo"]
        assert {(app.badge, app.suggested_operation) for app in demo} == {(None, None)}


class TestRefresh:
    @pytest.mark.parametrize(
        ("installed", "broken", "state", "gui_click", "cli_click", "first", "last"),
        [
            (None, (), PackageState.NOT_INSTALLED, Action.INSTALL, Action.INSTALL, (), ()),
            (
                None,
                ("demo-tool",),
                PackageState.BROKEN,
                Action.REINSTALL,
                Action.REINSTALL,
                (),
                (Action.UNINSTALL,),
            ),
            (
                tool("demo-tool"),
                (),
                PackageState.INSTALLED,
                Action.LAUNCH,
                Action.INFORMATION,
                (Action.UPDATE,),
                (Action.REINSTALL, Action.UNINSTALL),
            ),
            (
                tool("demo-tool", extras=()),
                (),
                PackageState.INSTALLATION_CHANGE,
                Action.LAUNCH,
                Action.INFORMATION,
                (Action.UPDATE,),
                (Action.REINSTALL, Action.UNINSTALL),
            ),
        ],
    )
    def test_each_state_gives_its_click_and_actions(
        self, fake_installed, installed, broken, state, gui_click, cli_click, first, last
    ) -> None:
        fake_installed(*([installed] if installed else []), broken=broken)

        result = refresh()

        cli_first = first if cli_click is Action.INFORMATION else (cli_click, *first)
        assert demo_applications(result) == {
            "gui": (state, gui_click, (gui_click, *first, Action.DOCUMENTATION, Action.INFORMATION, *last)),
            "cli": (state, cli_click, (*cli_first, Action.INFORMATION, *last)),
        }
        assert all(app.installed is installed for app in result.applications if app.package.id == "demo")

    @pytest.mark.parametrize(
        ("tag", "update"),
        [("v1.0", ()), (None, (Action.UPDATE,))],
    )
    def test_git_package_offers_update_only_if_it_follows_release_tags(
        self, fake_installed, git_definition, tag, update
    ) -> None:
        git_definition(tag)
        fake_installed(tool("demo-tool", requirement=GitRequirement(GIT_URL, "v1.0")))

        assert demo_applications(refresh())["cli"] == (
            PackageState.INSTALLED,
            Action.INFORMATION,
            (*update, Action.INFORMATION, Action.REINSTALL, Action.UNINSTALL),
        )

    def test_shows_visible_applications_in_order_with_problems_and_reconciles_hidden_ones(
        self, fake_installed, user_config_directory
    ) -> None:
        definitions = user_config_directory / "definitions"
        (definitions / "broken.toml").write_text("[packages\n", encoding="utf-8")
        (definitions / "hide.toml").write_text(
            "[packages.rawtrace-qc.applications.gui]\nvisible = false\n", encoding="utf-8"
        )
        fake_installed(tool("rawtrace-qc"), tool("pycowsay"), broken=("cowsay",))

        state = refresh()

        assert [app.application.name for app in state.applications] == ["XlsxPress", "Demo", "Demo CLI"]
        assert [status.package.id for status in state.packages] == ["xlsxpress", "demo"]
        assert len(state.problems) == 1
        assert [t.name for t in state.unreferenced] == ["pycowsay"]
        assert state.broken == ("cowsay",)
        assert state.uv_problem is None

    @pytest.mark.parametrize(
        "error",
        [
            UvNotFoundError("uv is missing"),
            UvError("unreadable", command=["uv"], returncode=0, stdout="?", stderr=""),
        ],
    )
    def test_uv_problem_keeps_configuration_and_problems_but_leaves_only_information(
        self, fake_installed, user_config_directory, monkeypatch, error
    ) -> None:
        (user_config_directory / "definitions" / "broken.toml").write_text("[packages\n", encoding="utf-8")
        fake_installed(error=error)
        monkeypatch.setattr("perutzms_launcher.strip.autostart_available", lambda: True)

        state = refresh()

        assert state.uv_problem is error
        assert len(state.problems) == 1
        assert len(state.applications) == 4
        assert demo_applications(state) == {
            "gui": (None, Action.INFORMATION, (Action.DOCUMENTATION, Action.INFORMATION)),
            "cli": (None, Action.INFORMATION, (Action.INFORMATION,)),
        }
        assert all(app.installed is None for app in state.applications)
        assert state.packages == ()
        assert state.autostart_executable is None
        assert "cannot check" in state.autostart_problem

    def test_unreadable_list_keeps_only_applications_with_a_readable_program_startable(
        self, fake_installed, program_files
    ) -> None:
        stdout = "Demo_Tool 1.0 {new format}\n- demo-tool (bin/demo-tool.exe)\n"
        fake_installed(error=UnreadableToolListError("?", command=["uv"], returncode=0, stdout=stdout, stderr=""))

        state = refresh()

        assert demo_applications(state) == {
            "gui": (None, Action.LAUNCH, (Action.LAUNCH, Action.DOCUMENTATION, Action.INFORMATION)),
            "cli": (None, Action.INFORMATION, (Action.INFORMATION,)),
        }
        launched = next(app for app in state.applications if app.click is Action.LAUNCH)
        assert launched.executables == {"demo-tool": Path("bin/demo-tool.exe")}
        assert (state.packages, state.unreferenced, state.autostart_executable) == ((), (), None)

    @pytest.mark.parametrize(
        ("available", "running", "reason"),
        [(True, True, ""), (True, False, "installed with uv"), (False, True, "Windows")],
    )
    def test_autostart_is_offered_for_the_running_installed_launcher_where_available(
        self, fake_installed, monkeypatch, available, running, reason
    ) -> None:
        launcher = tool("perutzms-launcher", extras=())
        fake_installed(launcher)
        monkeypatch.setattr("perutzms_launcher.strip.autostart_available", lambda: available)
        monkeypatch.setattr(
            "perutzms_launcher.strip.running_launcher",
            lambda installed: installed.tools["perutzms-launcher"] if running else None,
        )

        state = refresh()

        expected = launcher.executables["perutzms-launcher"] if available and running else None
        assert state.autostart_executable == expected
        assert bool(state.autostart_problem) is bool(reason)
        assert reason in state.autostart_problem


class TestWithKnownPrograms:
    def test_failed_refreshes_keep_programs_until_a_good_refresh(self, fake_installed, program_files) -> None:
        fake_installed(tool("demo-tool"))
        good = refresh()
        fake_installed(error=UvNotFoundError("uv is missing"))

        failed = with_known_programs(with_known_programs(good, refresh()), refresh())

        assert demo_applications(failed) == {
            "gui": (None, Action.LAUNCH, (Action.LAUNCH, Action.DOCUMENTATION, Action.INFORMATION)),
            "cli": (None, Action.INFORMATION, (Action.INFORMATION,)),
        }
        assert all(app.installed is None for app in failed.applications)
        assert failed.packages == ()
        fake_installed()
        assert demo_applications(with_known_programs(failed, refresh()))["gui"][1] is Action.INSTALL

    def test_known_program_that_no_longer_exists_is_not_offered(self, fake_installed, program_files) -> None:
        fake_installed(tool("demo-tool"))
        good = refresh()
        (program_files / "demo-tool.exe").unlink()
        fake_installed(error=UvNotFoundError("uv is missing"))

        assert demo_applications(with_known_programs(good, refresh()))["gui"][1] is Action.INFORMATION

    def test_programs_of_an_unreadable_list_go_before_the_known_ones(self, fake_installed) -> None:
        fake_installed(tool("demo-tool"), tool("rawtrace-qc"))
        good = refresh()
        stdout = "demo-tool 2.0 {new format}\n- demo-tool (new/demo-tool.exe)\n"
        fake_installed(error=UnreadableToolListError("?", command=["uv"], returncode=0, stdout=stdout, stderr=""))

        state = with_known_programs(good, refresh())

        executables = {app.package.id: app.executables for app in state.applications}
        assert executables["demo"] == {"demo-tool": Path("new/demo-tool.exe")}
        assert executables["rawtrace-qc"] == {"rawtrace-qc": Path("bin/rawtrace-qc.exe")}


class TestUpdates:
    @pytest.mark.parametrize(
        ("definition", "installed", "update", "shown"),
        [
            ("pypi", tool("demo-tool"), PackageUpdate(Source.PYPI, "1.1"), True),
            ("pypi", tool("demo-tool", extras=()), PackageUpdate(Source.PYPI, "1.1"), False),
            (
                "git following tags",
                tool("demo-tool", requirement=GitRequirement(GIT_URL, "v1.0")),
                PackageUpdate(Source.GIT, "v1.1"),
                True,
            ),
            (
                "git at v1.0",
                tool("demo-tool", requirement=GitRequirement(GIT_URL, "v1.0")),
                PackageUpdate(Source.GIT, "v1.1"),
                False,
            ),
        ],
        ids=[
            "pypi",
            "pypi-installation-change",
            "git-following-tags",
            "git-fixed-tag",
        ],
    )
    def test_shows_an_update_only_while_it_applies(
        self, fake_installed, git_definition, definition, installed, update, shown
    ) -> None:
        if definition != "pypi":
            git_definition("v1.0" if definition == "git at v1.0" else None)
        fake_installed(installed)
        state = refresh()

        result = with_updates(state, {"demo": update})

        assert {app.update for app in result.applications if app.package.id == "demo"} == {update if shown else None}

    @pytest.mark.parametrize("failing", ["", "launcher", "configuration"])
    def test_failed_packages_launcher_and_configuration_keep_their_previous_update(self, failing) -> None:
        launcher = tool("perutzms-launcher", extras=())
        configuration = DownloadedConfiguration(
            "https://example.org/default_configuration.toml",
            b"",
            True,
            ConfigurationChanges(True, (ToolChange("Demo", "demo", ChangeKind.CHANGED, "Changed."),)),
        )
        previous = UpdateCheck(
            updates={
                "failed": PackageUpdate(Source.PYPI, "1.1"),
                "checked": PackageUpdate(Source.PYPI, "1.1"),
                "found": PackageUpdate(Source.PYPI, "1.1"),
            },
            failed=(),
            launcher=launcher,
            launcher_failed=False,
            configuration=configuration,
        )
        check = UpdateCheck(
            updates={"found": PackageUpdate(Source.PYPI, "1.2")},
            failed=("failed", "new"),
            launcher=None,
            launcher_failed=failing == "launcher",
            configuration_failed=failing == "configuration",
        )

        result = known_updates(previous, check)

        assert result.updates == {"failed": previous.updates["failed"], "found": PackageUpdate(Source.PYPI, "1.2")}
        assert result.launcher is (launcher if failing == "launcher" else None)
        assert result.configuration is (configuration if failing == "configuration" else None)
        assert (result.failed, result.launcher_failed, result.configuration_failed) == (
            check.failed,
            check.launcher_failed,
            check.configuration_failed,
        )
        assert known_updates(None, check) is check

    def test_updates_that_depend_on_cooldowns_are_forgotten(self) -> None:
        check = UpdateCheck(
            updates={"pypi": PackageUpdate(Source.PYPI, "1.1"), "git": PackageUpdate(Source.GIT, "v1.1")},
            failed=(),
            launcher=tool("perutzms-launcher", extras=()),
            launcher_failed=False,
        )

        result = without_cooldown_updates(check)

        assert (result.updates, result.launcher) == ({"git": check.updates["git"]}, None)

    @pytest.mark.parametrize(
        ("available", "postponed", "expected"),
        [
            ("2.0", None, UpdateNotice.CARD),
            ("2.0", "2.0", UpdateNotice.DOT),
            ("3.0", "2.0", UpdateNotice.CARD),
        ],
        ids=["new-version", "after-later", "next-version"],
    )
    def test_launcher_update_shows_a_card_until_it_is_postponed(self, available, postponed, expected) -> None:
        launcher = replace(tool("perutzms-launcher", extras=()), latest=available)
        check = UpdateCheck(updates={}, failed=(), launcher=launcher, launcher_failed=False)

        assert update_notice(check, postponed) is expected
        assert update_notice(without_cooldown_updates(check), postponed) is None
        assert update_notice(None, postponed) is None

    @pytest.mark.parametrize(
        ("failed", "failing", "day", "failure", "when"),
        [
            ((), "", 11, False, "at 14:05"),
            (("demo",), "", 11, True, "at 14:05"),
            ((), "launcher", 11, True, "at 14:05"),
            ((), "configuration", 11, True, "at 14:05"),
            ((), "", 10, False, "at 2026-12-10 14:05"),
        ],
    )
    def test_status_tells_when_and_whether_the_check_failed(self, failed, failing, day, failure, when) -> None:
        check = UpdateCheck(
            updates={},
            failed=failed,
            launcher=None,
            launcher_failed=failing == "launcher",
            configuration_failed=failing == "configuration",
        )

        status = check_status(
            check, datetime(2026, 12, day, 14, 5, tzinfo=UTC), now=datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
        )

        assert when in status
        assert status.startswith("Update check failed") == failure


class TestRunOperation:
    @pytest.mark.parametrize(
        ("action", "extras", "function", "argument"),
        [
            (Action.INSTALL, ("gui",), "install", "package"),
            (Action.REINSTALL, ("gui",), "reinstall", "package"),
            (Action.UPDATE, ("gui",), "update", "package"),
            (Action.UPDATE, (), "upgrade", "demo-tool"),
            (Action.UNINSTALL, ("gui",), "uninstall", "demo-tool"),
        ],
        ids=["install", "reinstall", "update", "update-with-installation-change", "uninstall"],
    )
    def test_runs_the_operation_with_the_package_or_tool_name(
        self, fake_installed, monkeypatch, action, extras, function, argument
    ) -> None:
        calls = []
        for name in ("install", "reinstall", "update", "upgrade", "uninstall"):
            monkeypatch.setattr(
                f"perutzms_launcher.strip.{name}", lambda arg, name=name, **options: calls.append((name, arg, options))
            )
        fake_installed(tool("demo-tool", extras=extras))
        application = next(app for app in refresh().applications if app.package.id == "demo")

        run_operation(application, action, COOLDOWNS)

        expected = application.package if argument == "package" else argument
        executable = Path("bin") / "demo-tool.exe"
        scripts = Path("tools") / "demo-tool" / "Scripts"
        options = {
            Action.INSTALL: {"cooldowns": COOLDOWNS},
            Action.UNINSTALL: {"executables": (executable, scripts / "python.exe", scripts / "pythonw.exe")},
        }.get(action, {"cooldowns": COOLDOWNS, "executables": (executable,)})
        assert calls == [(function, expected, options)]

    @pytest.mark.parametrize(
        ("action", "expected"),
        [(Action.REINSTALL, ("repair", "demo-tool", COOLDOWNS)), (Action.UNINSTALL, ("uninstall", "demo-tool", ()))],
    )
    def test_repairs_or_uninstalls_a_broken_package(self, fake_installed, monkeypatch, action, expected) -> None:
        calls = []
        monkeypatch.setattr(
            "perutzms_launcher.strip.repair",
            lambda package, *, cooldowns: calls.append(("repair", package.distribution, cooldowns)),
        )
        monkeypatch.setattr(
            "perutzms_launcher.strip.uninstall",
            lambda name, *, executables: calls.append(("uninstall", name, executables)),
        )
        fake_installed(broken=("demo-tool",))
        application = next(app for app in refresh().applications if app.package.id == "demo")

        run_operation(application, action, COOLDOWNS)

        assert calls == [expected]

    @pytest.mark.parametrize(("revision", "installed_tag"), [("v1.0", "v1.0"), ("main", None)])
    def test_update_of_a_git_package_following_tags_reinstalls_at_the_newest_tag(
        self, fake_installed, git_definition, monkeypatch, revision, installed_tag
    ) -> None:
        calls = []
        monkeypatch.setattr(
            "perutzms_launcher.strip.update_to_newest_tag",
            lambda *args, cooldowns, executables: calls.append((*args, cooldowns, executables)),
        )
        git_definition(None)
        fake_installed(tool("demo-tool", requirement=GitRequirement(GIT_URL, revision)))
        application = next(app for app in refresh().applications if app.package.id == "demo")

        run_operation(application, Action.UPDATE, COOLDOWNS)

        assert calls == [(application.package, installed_tag, COOLDOWNS, (Path("bin") / "demo-tool.exe",))]


@pytest.mark.parametrize(
    "error",
    [
        UvError("demo-tool could not be updated.", command=["uv"], returncode=1, stdout="", stderr=""),
        ToolInUseError("Close demo-tool."),
    ],
    ids=["uv-error", "running-tool"],
)
def test_update_packages_goes_on_after_a_failure(fake_installed, monkeypatch, error) -> None:
    calls = []

    def run(application, action, cooldowns) -> None:
        calls.append((application.application.id, action, cooldowns))
        if application is second:
            raise error

    monkeypatch.setattr("perutzms_launcher.strip.run_operation", run)
    fake_installed()
    first, second, third = refresh().applications[:3]

    failures = update_packages([first, second, third], COOLDOWNS)

    assert calls == [(app.application.id, Action.UPDATE, COOLDOWNS) for app in (first, second, third)]
    assert failures == ((second, error),)
