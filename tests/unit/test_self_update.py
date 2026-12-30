"""Unit tests for finding and applying an update of the launcher."""

from __future__ import annotations

import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from subprocess import Popen, TimeoutExpired

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher import REPAIR_COMMAND, UNKNOWN_VERSION
from perutzms_launcher.configuration import accepted_default_configuration_path
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import LaunchError, UvError
from perutzms_launcher.installed import (
    GitRequirement,
    InstalledTool,
    InstalledTools,
    Requirement,
    UrlRequirement,
)
from perutzms_launcher.self_update import (
    UPDATED_FROM_OPTION,
    apply_update,
    find_update,
    main,
    restart_outcome,
    start_update,
)
from perutzms_launcher.settings import Settings, save_settings
from perutzms_launcher.start import STARTUP_FAILED_EXIT_CODE
from perutzms_launcher.system import lock_instance

LIST_WITH_COOLDOWN = """
[packages.demo]
distribution = "demo"
source = "pypi"

[packages.demo.applications.gui]
name = "Demo"

[cooldowns]
perutzms-launcher = 2
"""


def launcher_tool(directory: Path, requirement: Requirement = None, latest: str | None = "0.3.0") -> InstalledTool:
    return InstalledTool(
        name="perutzms-launcher",
        version="0.2.0",
        requirement=requirement,
        extras=("demo",),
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


def outdated(*tools: InstalledTool) -> InstalledTools:
    return InstalledTools(tools={t.name: t for t in tools}, broken=())


@pytest.fixture
def executable(tmp_path: Path) -> Path:
    path = tmp_path / "bin" / "perutzms-launcher.exe"
    path.parent.mkdir()
    path.write_bytes(b"")
    return path


class FakeProcess:
    """A started launcher that ends with an exit code, or keeps running if it is None."""

    def __init__(self, returncode: int | None = None) -> None:
        self.returncode = returncode

    def wait(self, timeout: float) -> int:
        if self.returncode is None:
            raise TimeoutExpired("perutzms-launcher", timeout)
        return self.returncode


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    """Record the update and the started processes, and whether the lock was held at each."""
    calls = []

    def lock_is_free() -> bool:
        lock = lock_instance()
        if lock is not None:
            lock.release()
        return lock is not None

    def update(package: PackageDefinition, *, cooldowns: Cooldowns, executables: list[Path]) -> None:
        calls.append(("update", package, cooldowns, executables, lock_is_free()))

    def popen(command: list[str], **kwargs) -> FakeProcess:
        calls.append(("start", command, lock_is_free()))
        return FakeProcess()

    monkeypatch.setattr("perutzms_launcher.operations.update", update)
    monkeypatch.setattr("perutzms_launcher.self_update.subprocess.Popen", popen)
    return calls


@pytest.fixture
def installed_as(environment: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[Requirement], None]:
    """Make the running launcher an installed tool with the given requirement."""

    def install(requirement: Requirement) -> None:
        tools = outdated(launcher_tool(environment, requirement, latest=None))
        monkeypatch.setattr("perutzms_launcher.self_update.read_installed_tools", lambda: tools)

    install(None)
    return install


class TestFindUpdate:
    @pytest.mark.parametrize(
        "requirement", [None, SpecifierSet(">=0.2")], ids=["no-constraint", "constraint-allows-it"]
    )
    def test_returns_installed_launcher_with_newer_version(self, environment, requirement) -> None:
        tool = launcher_tool(environment, requirement)

        assert find_update(outdated(tool)) == tool

    def test_returns_none_when_launcher_is_up_to_date_or_not_installed(self, environment) -> None:
        assert find_update(outdated()) is None

    def test_returns_none_when_latest_version_is_unknown(self, environment) -> None:
        assert find_update(outdated(launcher_tool(environment, latest=None))) is None

    def test_returns_none_when_running_launcher_is_another_copy(self, environment) -> None:
        other = environment.parent / "other"
        other.mkdir()

        assert find_update(outdated(launcher_tool(other))) is None

    def test_returns_none_without_the_launcher_executable(self, environment) -> None:
        tool = replace(launcher_tool(environment), executables={})

        assert find_update(outdated(tool)) is None

    @pytest.mark.parametrize(
        "requirement",
        [
            SpecifierSet("<0.3"),
            GitRequirement("https://github.com/maxperutzlabs-ms/perutzms-launcher", "v0.2.0"),
            UrlRequirement("file:///C:/Users/user/perutzms-launcher"),
        ],
        ids=["version-constraint", "git", "folder"],
    )
    def test_returns_none_when_update_would_not_install_newer_version(self, environment, requirement) -> None:
        assert find_update(outdated(launcher_tool(environment, requirement))) is None


class TestStartUpdate:
    def test_starts_helper_with_launcher_executable_and_version(self, environment, calls) -> None:
        tool = launcher_tool(environment)

        start_update(tool)

        assert calls == [
            (
                "start",
                [
                    sys.executable,
                    "-m",
                    "perutzms_launcher.self_update",
                    str(tool.executables["perutzms-launcher"]),
                    "0.2.0",
                ],
                True,
            )
        ]

    def test_raises_launch_error_when_helper_cannot_start(self, environment, monkeypatch) -> None:
        def popen(command: list[str], **kwargs) -> None:
            raise OSError("cannot start")

        monkeypatch.setattr("perutzms_launcher.self_update.subprocess.Popen", popen)

        with pytest.raises(LaunchError):
            start_update(launcher_tool(environment))


@pytest.mark.usefixtures("installed_as")
class TestApplyUpdate:
    @pytest.mark.parametrize("constraint", [None, SpecifierSet("<1")], ids=["no-constraint", "constraint"])
    def test_updates_as_installed_while_holding_lock_then_starts_launcher(
        self, executable, calls, message_box, installed_as, constraint
    ) -> None:
        installed_as(constraint)
        save_settings(Settings(cooldown=3, package_cooldowns={"demo": 0}))
        accepted_default_configuration_path().write_text(LIST_WITH_COOLDOWN, encoding="utf-8")

        apply_update(executable, "0.2.0")

        assert calls == [
            (
                "update",
                PackageDefinition(
                    id="perutzms-launcher",
                    distribution="perutzms-launcher",
                    source=Source.PYPI,
                    url=None,
                    tag=None,
                    extras=("demo",),
                    version=constraint,
                    applications={},
                ),
                Cooldowns(general=3, packages={"perutzms-launcher": 2, "demo": 0}),
                [executable],
                False,
            ),
            ("start", [str(executable), UPDATED_FROM_OPTION, "0.2.0"], True),
        ]
        assert message_box == []

    @pytest.mark.parametrize(
        "error",
        [UvError("failed", command=["uv"], returncode=1, stdout="", stderr=""), RuntimeError("unexpected")],
        ids=["uv-error", "unexpected-error"],
    )
    def test_starts_launcher_after_failed_update(self, executable, calls, message_box, monkeypatch, error) -> None:
        def update(package: PackageDefinition, *, cooldowns: Cooldowns, executables: list[Path]) -> None:
            raise error

        monkeypatch.setattr("perutzms_launcher.operations.update", update)

        apply_update(executable, "0.2.0")

        assert calls == [("start", [str(executable), UPDATED_FROM_OPTION, "0.2.0"], True)]
        assert message_box == []

    def test_does_not_replace_a_launcher_installed_from_git(self, executable, calls, installed_as) -> None:
        installed_as(GitRequirement("https://github.com/maxperutzlabs-ms/perutzms-launcher", "v0.2.0"))

        apply_update(executable, "0.2.0")

        assert calls == [("start", [str(executable), UPDATED_FROM_OPTION, "0.2.0"], True)]

    def test_shows_message_while_another_launcher_holds_lock(self, executable, calls, message_box) -> None:
        lock = lock_instance()
        assert lock is not None

        apply_update(executable, "0.2.0", timeout=0.5)

        assert calls == []
        assert len(message_box) == 1
        assert message_box[0][2] is False
        assert "still running" in message_box[0][1]

    @pytest.mark.skipif(sys.platform != "win32", reason="a running program's file is locked only on Windows")
    def test_shows_message_while_launcher_executable_runs(self, calls, message_box) -> None:
        with Popen([sys.executable, "-c", "import time; time.sleep(30)"]) as process:
            try:
                apply_update(Path(sys.executable), "0.2.0", timeout=0.5)
            finally:
                process.kill()

        assert calls == []
        assert len(message_box) == 1
        assert message_box[0][2] is False
        assert "did not close" in message_box[0][1]

    def test_shows_repair_command_when_launcher_cannot_start_again(
        self, executable, calls, message_box, monkeypatch
    ) -> None:
        def popen(command: list[str], **kwargs) -> None:
            raise OSError("cannot start")

        monkeypatch.setattr("perutzms_launcher.self_update.subprocess.Popen", popen)

        apply_update(executable, "0.2.0")

        assert len(message_box) == 1
        assert message_box[0][2] is True
        assert "Ctrl+C" in message_box[0][1]
        assert "close it before running" in message_box[0][1]
        assert "uv tool install --managed-python --force perutzms-launcher" in message_box[0][1]

    @pytest.mark.parametrize(("returncode", "shown"), [(1, True), (STARTUP_FAILED_EXIT_CODE, False), (0, False)])
    def test_shows_repair_command_when_restarted_launcher_ends_with_unreported_error(
        self, executable, calls, message_box, monkeypatch, returncode, shown
    ) -> None:
        monkeypatch.setattr(
            "perutzms_launcher.self_update.subprocess.Popen", lambda command, **kwargs: FakeProcess(returncode)
        )

        apply_update(executable, "0.2.0")

        assert [REPAIR_COMMAND in message for _, message, _ in message_box] == ([True] if shown else [])


class TestRestartOutcome:
    @pytest.mark.parametrize(
        ("version", "updated", "expected"),
        [
            ("0.3.0", True, "updated to version 0.3.0"),
            ("0.2.0", False, "still at version 0.2.0"),
            (UNKNOWN_VERSION, False, REPAIR_COMMAND),
        ],
    )
    def test_says_whether_the_launcher_was_updated(self, monkeypatch, version, updated, expected) -> None:
        monkeypatch.setattr("perutzms_launcher.self_update.__version__", version)

        outcome = restart_outcome(["perutzms-launcher", UPDATED_FROM_OPTION, "0.2.0"])

        assert outcome is not None
        assert outcome.updated is updated
        assert expected in outcome.message

    def test_returns_none_without_a_restart_by_the_helper(self) -> None:
        assert restart_outcome(["perutzms-launcher"]) is None


class TestMain:
    def test_continues_without_log_file_when_logging_fails(self, monkeypatch: pytest.MonkeyPatch, message_box) -> None:
        applied: list[tuple[Path, str]] = []

        def raise_os_error() -> Path:
            raise OSError("denied")

        monkeypatch.setattr("perutzms_launcher.self_update.configure_logging", raise_os_error)
        monkeypatch.setattr(
            "perutzms_launcher.self_update.apply_update",
            lambda executable, version: applied.append((executable, version)),
        )

        assert main(["perutzms-launcher.exe", "0.2.0"]) == 0
        assert applied == [(Path("perutzms-launcher.exe"), "0.2.0")]
        assert message_box == []

    @pytest.mark.parametrize("log_fails", [False, True], ids=["with-log", "without-log"])
    def test_shows_message_box_and_returns_one_on_unexpected_error(
        self, monkeypatch: pytest.MonkeyPatch, message_box, user_log_directory, log_fails: bool
    ) -> None:
        if log_fails:

            def raise_os_error() -> Path:
                raise OSError("denied")

            monkeypatch.setattr("perutzms_launcher.self_update.configure_logging", raise_os_error)

        assert main(["only-one"]) == 1
        assert len(message_box) == 1
        _title, message, error = message_box[0]
        assert error is True
        assert str(user_log_directory) in message
        assert "close it and start the launcher again" in message
        assert "uv tool install --managed-python --force perutzms-launcher" in message
        if log_fails:
            assert "could not be opened" in message
            assert "ValueError:" in message
