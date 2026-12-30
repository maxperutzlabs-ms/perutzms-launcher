"""Unit tests for installing, reinstalling, uninstalling and upgrading packages."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher import operations
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import ApplicationDefinition, PackageDefinition, Source
from perutzms_launcher.errors import ToolInUseError, UvError, UvTimeoutError
from perutzms_launcher.installed import InstalledTool

DATA = Path(__file__).parents[1] / "data"
RECORDINGS = DATA / "uv-0.13.13"
APPLICATIONS = {
    "gui": ApplicationDefinition(
        id="gui", name="Demo", entry_point="demo-tool", description=None, visible=True, documentation=None, icon=None
    )
}
GIT_URL = "https://example.org/lab/demo-tool"
COOLDOWNS = Cooldowns(general=7, packages={"demo-lib": 1})
COOLDOWN_ARGUMENTS = COOLDOWNS.arguments()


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
def fake_tags(monkeypatch: pytest.MonkeyPatch) -> Callable[..., None]:
    def set_tags(*tags: str) -> None:
        stdout = "".join(f"0000000000000000000000000000000000000000\trefs/tags/{tag}\n" for tag in tags)
        monkeypatch.setattr("perutzms_launcher.git.shutil.which", lambda _: "git.exe")
        monkeypatch.setattr(
            "perutzms_launcher.process.run", lambda command, **_: subprocess.CompletedProcess(command, 0, stdout, "")
        )

    return set_tags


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
    def test_installing_operations_use_managed_python_and_the_cooldowns(
        self, uv_calls: list[list[str]], definition: PackageDefinition, requirement: str
    ) -> None:
        operations.install(definition, cooldowns=COOLDOWNS)
        operations.reinstall(definition, cooldowns=COOLDOWNS, executables=(), programs=())
        operations.repair(definition, cooldowns=COOLDOWNS)

        assert uv_calls == [
            ["tool", "install", "--managed-python", *COOLDOWN_ARGUMENTS, requirement],
            ["tool", "install", "--managed-python", "--reinstall", *COOLDOWN_ARGUMENTS, requirement],
            ["tool", "install", "--managed-python", "--force", *COOLDOWN_ARGUMENTS, requirement],
        ]

    def test_install_and_reinstall_follow_the_newest_release_tag(
        self, uv_calls: list[list[str]], fake_tags: Callable[..., None]
    ) -> None:
        fake_tags("v0.9", "v1.1", "v2.0")
        definition = package(Source.GIT, url=GIT_URL, version="<2")

        operations.install(definition, cooldowns=COOLDOWNS)
        operations.reinstall(definition, cooldowns=COOLDOWNS, executables=(), programs=())

        requirement = f"demo-tool @ git+{GIT_URL}@v1.1"
        assert uv_calls == [
            ["tool", "install", "--managed-python", *COOLDOWN_ARGUMENTS, requirement],
            ["tool", "install", "--managed-python", "--reinstall", *COOLDOWN_ARGUMENTS, requirement],
        ]

    @pytest.mark.parametrize(
        ("installed_tag", "expected"),
        [("v1.0", True), ("v1.1", False), ("1.1.0", False), ("v2.0rc1", False), ("main", True), (None, True)],
    )
    def test_update_to_newest_tag_reinstalls_only_if_the_tag_changes(
        self, uv_calls: list[list[str]], fake_tags: Callable[..., None], installed_tag: str | None, expected: bool
    ) -> None:
        fake_tags("v1.0", "v1.1")

        operations.update_to_newest_tag(
            package(Source.GIT, url=GIT_URL), installed_tag, cooldowns=COOLDOWNS, executables=()
        )

        requirement = f"demo-tool @ git+{GIT_URL}@v1.1"
        reinstall = ["tool", "install", "--managed-python", "--reinstall", *COOLDOWN_ARGUMENTS, requirement]
        assert uv_calls == ([reinstall] if expected else [])

    def test_update_installs_the_definition_with_upgrade(self, uv_calls: list[list[str]]) -> None:
        operations.update(package(version="<2"), cooldowns=COOLDOWNS, executables=())

        assert uv_calls == [["tool", "install", "--managed-python", "--upgrade", *COOLDOWN_ARGUMENTS, "demo-tool<2"]]

    def test_uninstall_and_upgrade_use_the_tool_name(self, uv_calls: list[list[str]]) -> None:
        operations.uninstall("pycowsay", executables=())
        operations.upgrade("pycowsay", cooldowns=COOLDOWNS, executables=())

        assert uv_calls == [["tool", "uninstall", "pycowsay"], ["tool", "upgrade", *COOLDOWN_ARGUMENTS, "pycowsay"]]


class TestIsHeldBack:
    TOOL = InstalledTool(
        name="demo-tool",
        version="1.0",
        requirement=None,
        extras=("gui", "cli"),
        directory=Path.cwd() / "tools" / "demo-tool",
        executables={},
        latest="2.0",
    )

    def test_tries_the_newer_version_outside_the_working_folder(self, uv_calls: list[list[str]]) -> None:
        assert not operations.is_held_back(self.TOOL, cooldowns=COOLDOWNS)

        dry_run = ["pip", "install", "--dry-run", "--python", str(self.TOOL.directory)]
        assert uv_calls == [
            ["--directory", Path.cwd().anchor, *dry_run, *COOLDOWN_ARGUMENTS, "demo-tool[gui,cli]==2.0"]
        ]

    @pytest.mark.parametrize("version", ["0.11.33", "0.13.13", "0.14.0"])
    @pytest.mark.parametrize(
        ("recording", "expected"),
        [
            ("install-exclude-newer", True),
            ("install-exclude-newer-package", True),
            ("install-no-matching-version", False),
            ("install-no-network", False),
        ],
    )
    def test_only_a_cooldown_holds_a_version_back(
        self, failing_uv: Callable[..., None], version: str, recording: str, expected: bool
    ) -> None:
        failing_uv((DATA / f"uv-{version}" / f"{recording}.stderr").read_text(encoding="utf-8"))

        assert operations.is_held_back(self.TOOL, cooldowns=COOLDOWNS) is expected

    @pytest.mark.parametrize("version", ["0.11.33", "0.13.13", "0.14.0"])
    def test_fails_for_an_index_without_upload_dates(self, failing_uv: Callable[..., None], version: str) -> None:
        failing_uv((DATA / f"uv-{version}" / "install-no-upload-date.stderr").read_text(encoding="utf-8"))

        with pytest.raises(UvError, match="0 days"):
            operations.is_held_back(self.TOOL, cooldowns=COOLDOWNS)

    def test_rejects_a_version_that_an_update_does_not_install(self, uv_calls: list[list[str]]) -> None:
        with pytest.raises(ValueError, match="demo-tool"):
            operations.is_held_back(replace(self.TOOL, requirement=SpecifierSet("<2")), cooldowns=COOLDOWNS)

        assert uv_calls == []


class TestRunningTool:
    @pytest.mark.parametrize(
        "operation",
        [
            lambda executables: operations.reinstall(
                package(), cooldowns=COOLDOWNS, executables=executables, programs=()
            ),
            lambda executables: operations.update(package(), cooldowns=COOLDOWNS, executables=executables),
            lambda executables: operations.uninstall("demo-tool", executables=executables),
            lambda executables: operations.upgrade("demo-tool", cooldowns=COOLDOWNS, executables=executables),
            lambda executables: operations.update_to_newest_tag(
                package(Source.GIT, url=GIT_URL), "v1.0", cooldowns=COOLDOWNS, executables=executables
            ),
        ],
        ids=["reinstall", "update", "uninstall", "upgrade", "update-to-newest-tag"],
    )
    def test_is_not_changed(
        self,
        uv_calls: list[list[str]],
        fake_tags: Callable[..., None],
        monkeypatch: pytest.MonkeyPatch,
        operation: Callable[[list[Path]], None],
    ) -> None:
        fake_tags("v1.1")
        running = Path("demo-tool.exe")
        monkeypatch.setattr("perutzms_launcher.system.is_in_use", lambda path: path == running)

        with pytest.raises(ToolInUseError, match="Close demo-tool"):
            operation([Path("demo-cli.exe"), running])

        assert uv_calls == []


@pytest.mark.parametrize("version", ["0.11.33", "0.13.13", "0.14.0"])
class TestReinstallOfADamagedTool:
    @pytest.fixture
    def commands(self, monkeypatch: pytest.MonkeyPatch, version: str, recording: str) -> list[list[str]]:
        commands: list[list[str]] = []
        stderr = (DATA / f"uv-{version}" / f"{recording}.stderr").read_text(encoding="utf-8")

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            command = ["uv", *arguments]
            commands.append(list(arguments))
            if "--reinstall" in arguments:
                raise UvError("generic", command=command, returncode=2, stdout="", stderr=stderr)
            return subprocess.CompletedProcess(command, 0, "", "")

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)
        return commands

    @pytest.mark.parametrize("recording", ["reinstall-damaged"])
    def test_uninstalls_and_installs_without_force(self, commands: list[list[str]]) -> None:
        operations.reinstall(package(), cooldowns=COOLDOWNS, executables=(), programs=())

        assert commands[1:] == [
            ["tool", "uninstall", "demo-tool"],
            ["tool", "install", "--managed-python", *COOLDOWN_ARGUMENTS, "demo-tool"],
        ]

    @pytest.mark.parametrize("recording", ["reinstall-damaged"])
    def test_says_that_the_tool_is_gone_if_the_new_installation_fails(
        self, monkeypatch: pytest.MonkeyPatch, version: str, recording: str
    ) -> None:
        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            command = ["uv", *arguments]
            if "uninstall" in arguments:
                return subprocess.CompletedProcess(command, 0, "", "")
            stderr = "error: unknown"
            if "--reinstall" in arguments:
                stderr = (DATA / f"uv-{version}" / f"{recording}.stderr").read_text(encoding="utf-8")
            raise UvError("generic", command=command, returncode=2, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        with pytest.raises(UvError, match="no longer installed"):
            operations.reinstall(package(), cooldowns=COOLDOWNS, executables=(), programs=())

    @pytest.mark.parametrize("recording", ["reinstall-file-in-use", "reinstall-damaged-file-in-use"])
    def test_does_not_uninstall_while_a_file_is_in_use(self, commands: list[list[str]]) -> None:
        with pytest.raises(UvError, match="in use"):
            operations.reinstall(package(), cooldowns=COOLDOWNS, executables=(), programs=())

        assert len(commands) == 1

    @pytest.mark.parametrize("recording", ["reinstall-damaged"])
    def test_does_not_uninstall_while_a_program_of_the_tool_runs(
        self, commands: list[list[str]], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr("perutzms_launcher.system.is_in_use", lambda path: path.name == "pythonw.exe")

        with pytest.raises(ToolInUseError):
            operations.reinstall(package(), cooldowns=COOLDOWNS, executables=(), programs=[Path("pythonw.exe")])

        assert len(commands) == 1


class TestFailures:
    @pytest.mark.parametrize("version", ["0.11.33", "0.13.13", "0.14.0"])
    @pytest.mark.parametrize(
        ("recording", "operation", "hint"),
        [
            ("install-git-git-missing", lambda: operations.install(GIT_PACKAGE, cooldowns=COOLDOWNS), "Install Git"),
            (
                "install-git-no-credentials",
                lambda: operations.install(GIT_PACKAGE, cooldowns=COOLDOWNS),
                "could not be reached",
            ),
            (
                "install-git-repository-not-found",
                lambda: operations.install(GIT_PACKAGE, cooldowns=COOLDOWNS),
                "could not be reached",
            ),
            ("install-git-tag-not-found", lambda: operations.install(GIT_PACKAGE, cooldowns=COOLDOWNS), "'tag'"),
            (
                "install-git-no-network",
                lambda: operations.install(GIT_PACKAGE, cooldowns=COOLDOWNS),
                "could not be contacted",
            ),
            ("install-no-network", lambda: operations.install(package(), cooldowns=COOLDOWNS), "package index"),
            ("install-exclude-newer", lambda: operations.install(package(), cooldowns=COOLDOWNS), "too new"),
            ("install-exclude-newer-package", lambda: operations.install(package(), cooldowns=COOLDOWNS), "too new"),
            ("install-no-upload-date", lambda: operations.install(package(), cooldowns=COOLDOWNS), "0 days"),
            ("install-no-matching-version", lambda: operations.install(package(), cooldowns=COOLDOWNS), "no release"),
            (
                "install-executable-exists",
                lambda: operations.install(package(), cooldowns=COOLDOWNS),
                "pycowsay.exe already exist",
            ),
            (
                "upgrade-no-network",
                lambda: operations.upgrade("demo-tool", cooldowns=COOLDOWNS, executables=()),
                "package index",
            ),
            (
                "upgrade-no-matching-version",
                lambda: operations.upgrade("demo-tool", cooldowns=COOLDOWNS, executables=()),
                "no release",
            ),
            ("uninstall-running", lambda: operations.uninstall("demo-tool", executables=()), "in use"),
            (
                "reinstall-damaged",
                lambda: operations.update(package(), cooldowns=COOLDOWNS, executables=()),
                '"Reinstall"',
            ),
            (
                "update-damaged-no-new-version",
                lambda: operations.update(package(), cooldowns=COOLDOWNS, executables=()),
                '"Reinstall"',
            ),
            (
                "upgrade-damaged",
                lambda: operations.upgrade("demo-tool", cooldowns=COOLDOWNS, executables=()),
                '"Reinstall"',
            ),
        ],
    )
    def test_recognises_known_failures(
        self, failing_uv: Callable[..., None], version: str, recording: str, operation: Callable[[], None], hint: str
    ) -> None:
        stderr = (DATA / f"uv-{version}" / f"{recording}.stderr").read_text(encoding="utf-8")
        failing_uv(stderr)

        with pytest.raises(UvError) as error_info:
            operation()

        assert hint in str(error_info.value)
        assert error_info.value.stderr == stderr

    def test_executable_exists_names_owning_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stderr = (RECORDINGS / "install-executable-exists.stderr").read_text(encoding="utf-8")
        tool_list = "other-tool v1.0.0 (C:\\tools\\other-tool)\n- pycowsay (C:/bin/PYCOWSAY.EXE)\n"

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            if arguments[0] == "tool" and arguments[1] == "list":
                return subprocess.CompletedProcess(["uv", *arguments], 0, tool_list, "")
            raise UvError("generic", command=["uv", *arguments], returncode=2, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        with pytest.raises(UvError) as error_info:
            operations.install(package(), cooldowns=COOLDOWNS)

        message = str(error_info.value)
        assert "pycowsay.exe" in message
        assert "other-tool" in message
        assert "Uninstall" in message

    def test_executables_exist_plural_lists_all_files(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stderr = "error: Executables already exist: demo-a.exe, demo-b.exe (use `--force` to overwrite)\n"
        tool_list = "other-tool v1.0.0 (C:\\tools\\other-tool)\n- demo-a (C:/bin/demo-a.exe)\n"

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            if arguments[0] == "tool" and arguments[1] == "list":
                return subprocess.CompletedProcess(["uv", *arguments], 0, tool_list, "")
            if list(arguments) == ["tool", "dir", "--bin"]:
                return subprocess.CompletedProcess(["uv", *arguments], 0, "C:\\Users\\user\\.local\\bin\n", "")
            raise UvError("generic", command=["uv", *arguments], returncode=2, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        with pytest.raises(UvError) as error_info:
            operations.install(package(), cooldowns=COOLDOWNS)

        message = str(error_info.value)
        assert "demo-a.exe" in message
        assert "other-tool" in message
        assert str(Path("C:\\Users\\user\\.local\\bin") / "demo-b.exe") in message

    @pytest.mark.parametrize(
        ("list_fails", "bin_dir", "expected"),
        [
            (False, "C:\\Users\\user\\.local\\bin", str(Path("C:\\Users\\user\\.local\\bin") / "pycowsay.exe")),
            (True, "C:\\Users\\user\\.local\\bin", str(Path("C:\\Users\\user\\.local\\bin") / "pycowsay.exe")),
            (True, None, "pycowsay.exe"),
        ],
    )
    def test_executable_exists_without_owner_names_path_or_falls_back(
        self, monkeypatch: pytest.MonkeyPatch, list_fails: bool, bin_dir: str | None, expected: str
    ) -> None:
        stderr = (RECORDINGS / "install-executable-exists.stderr").read_text(encoding="utf-8")

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            if arguments[0] == "tool" and arguments[1] == "list":
                if list_fails:
                    raise UvError("failed", command=["uv", *arguments], returncode=1, stdout="", stderr="")
                return subprocess.CompletedProcess(["uv", *arguments], 0, "", "")
            if list(arguments) == ["tool", "dir", "--bin"]:
                if bin_dir is None:
                    raise UvError("failed", command=["uv", *arguments], returncode=1, stdout="", stderr="")
                return subprocess.CompletedProcess(["uv", *arguments], 0, f"{bin_dir}\n", "")
            raise UvError("generic", command=["uv", *arguments], returncode=2, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        with pytest.raises(UvError) as error_info:
            operations.install(package(), cooldowns=COOLDOWNS)

        message = str(error_info.value)
        assert expected in message
        assert "Remove or rename" in message

    def test_executable_exists_mentions_damaged_tool(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stderr = (RECORDINGS / "install-executable-exists.stderr").read_text(encoding="utf-8")
        list_stderr = "warning: Ignoring malformed tool `broken-tool`\n"

        def run_uv(arguments: Sequence[str], **_: object) -> subprocess.CompletedProcess[str]:
            if arguments[0] == "tool" and arguments[1] == "list":
                return subprocess.CompletedProcess(["uv", *arguments], 0, "", list_stderr)
            if list(arguments) == ["tool", "dir", "--bin"]:
                return subprocess.CompletedProcess(["uv", *arguments], 0, "C:\\Users\\user\\.local\\bin\n", "")
            raise UvError("generic", command=["uv", *arguments], returncode=2, stdout="", stderr=stderr)

        monkeypatch.setattr("perutzms_launcher.uv.run_uv", run_uv)

        with pytest.raises(UvError) as error_info:
            operations.install(package(), cooldowns=COOLDOWNS)

        assert "broken-tool" in str(error_info.value)

    @pytest.mark.parametrize(
        ("error_class", "returncode", "hint"), [(UvError, 2, "Try again"), (UvTimeoutError, None, "in time")]
    )
    def test_names_the_package_in_other_failures(
        self, failing_uv: Callable[..., None], error_class: type[UvError], returncode: int | None, hint: str
    ) -> None:
        failing_uv("error: something unexpected", error_class, returncode)

        with pytest.raises(error_class) as error_info:
            operations.upgrade("demo-tool", cooldowns=COOLDOWNS, executables=())

        assert "demo-tool" in str(error_info.value)
        assert hint in str(error_info.value)
        assert "something unexpected" not in str(error_info.value)
