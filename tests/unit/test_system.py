"""Unit tests for the platform layer."""

from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from perutzms_launcher.errors import AutostartError
from perutzms_launcher.system import (
    activate_window,
    animations_enabled,
    autostart_available,
    autostart_enabled,
    disable_autostart,
    enable_autostart,
    find_uv,
    has_visible_window,
    is_in_use,
    lock_instance,
    set_application_id,
    show_message_box,
)

UV_NAME = "uv.exe" if sys.platform == "win32" else "uv"

HOLD_LOCK = """
import sys
from pathlib import Path
from perutzms_launcher import system
system.user_config_directory = lambda: Path(sys.argv[1])
assert system.lock_instance() is not None
print("locked", flush=True)
sys.stdin.read()
"""


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("PATH", str(tmp_path / "path"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for variable in ("UV_INSTALL_DIR", "XDG_BIN_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(variable, raising=False)
    return home


def make_uv(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / UV_NAME
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


class TestFindUv:
    def test_prefers_uv_on_path(self, home: Path, tmp_path: Path) -> None:
        make_uv(home / ".local" / "bin")
        on_path = make_uv(tmp_path / "path")

        assert find_uv() == on_path

    def test_prefers_uv_install_dir_over_default_folder(
        self, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        make_uv(home / ".local" / "bin")
        custom = make_uv(tmp_path / "custom")
        monkeypatch.setenv("UV_INSTALL_DIR", str(tmp_path / "custom"))

        assert find_uv() == custom

    @pytest.mark.parametrize(
        ("variable", "folder"),
        [(None, Path(".local", "bin")), (None, Path(".cargo", "bin")), ("XDG_DATA_HOME", Path("bin"))],
    )
    def test_finds_uv_in_install_folders(
        self, home: Path, monkeypatch: pytest.MonkeyPatch, variable: str | None, folder: Path
    ) -> None:
        if variable is not None:
            monkeypatch.setenv(variable, str(home / "data"))
        installed = make_uv(home / folder)

        assert find_uv() == installed

    def test_returns_none_if_uv_is_missing(self, home: Path) -> None:
        assert find_uv() is None


class TestLockInstance:
    def test_second_lock_fails_until_the_first_is_released(self) -> None:
        first = lock_instance()
        assert first is not None
        assert lock_instance() is None

        first.release()

        second = lock_instance()
        assert second is not None
        second.release()

    def test_lock_of_another_process_is_freed_when_it_is_killed(self, user_config_directory: Path) -> None:
        with subprocess.Popen(
            [sys.executable, "-c", HOLD_LOCK, str(user_config_directory)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        ) as holder:
            assert holder.stdout is not None
            assert holder.stdout.readline() == "locked\n"
            assert lock_instance() is None
            holder.kill()

        deadline = time.monotonic() + 5
        while (lock := lock_instance()) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert lock is not None
        lock.release()


def read_autostart_value(key_name: str) -> str:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_name) as key:
        return winreg.QueryValueEx(key, "perutzms-launcher")[0]


class TestIsInUse:
    @pytest.mark.skipif(sys.platform != "win32", reason="a running program's file is locked only on Windows")
    def test_tells_whether_the_program_runs(self, tmp_path: Path) -> None:
        program = tmp_path / "program.exe"
        assert not is_in_use(program)
        shutil.copy(Path(os.environ["SystemRoot"], "System32", "PING.EXE"), program)
        assert not is_in_use(program)

        with subprocess.Popen([str(program), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL) as process:
            try:
                assert is_in_use(program)
            finally:
                process.kill()

    def test_returns_false_outside_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")

        assert not is_in_use(Path(sys.executable))


class TestAutostart:
    @pytest.mark.skipif(sys.platform != "win32", reason="autostart uses the Windows registry")
    def test_enable_writes_the_quoted_path_and_disable_removes_it(self, autostart_key: str) -> None:
        executable = Path(r"C:\Users\Jane Doe\.local\bin\perutzms-launcher.exe")
        assert autostart_enabled() is False

        enable_autostart(Path("old.exe"))
        enable_autostart(executable)

        assert autostart_enabled() is True
        assert read_autostart_value(autostart_key) == f'"{executable}"'

        disable_autostart()
        disable_autostart()

        assert autostart_enabled() is False

    @pytest.mark.skipif(sys.platform != "win32", reason="autostart uses the Windows registry")
    @pytest.mark.parametrize(("function", "failing"), [("enable", "SetValueEx"), ("disable", "DeleteValue")])
    def test_registry_failure_raises_autostart_error(
        self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, function: str, failing: str
    ) -> None:
        import winreg

        enable_autostart(Path("perutzms-launcher.exe"))

        def fail(*args: object) -> None:
            raise PermissionError("access denied")

        monkeypatch.setattr(winreg, failing, fail)

        with pytest.raises(AutostartError):
            if function == "enable":
                enable_autostart(Path("perutzms-launcher.exe"))
            else:
                disable_autostart()
        assert "access denied" in caplog.text

    def test_is_not_available_outside_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")

        assert autostart_available() is False
        assert autostart_enabled() is False
        with pytest.raises(NotImplementedError):
            enable_autostart(Path("perutzms-launcher"))


class TestActivateWindow:
    @pytest.mark.skipif(sys.platform != "win32", reason="window activation uses Win32")
    @pytest.mark.parametrize("minimised", [False, True])
    def test_activates_root_owner_and_restores_when_minimised(
        self, monkeypatch: pytest.MonkeyPatch, minimised: bool
    ) -> None:
        user32 = MagicMock()
        user32.FindWindowW.return_value = 100
        user32.GetAncestor.return_value = 200
        user32.IsIconic.return_value = int(minimised)
        monkeypatch.setattr(ctypes, "WinDLL", lambda name: user32)

        assert activate_window("PerutzMS Launcher") is True

        user32.FindWindowW.assert_called_once_with(None, "PerutzMS Launcher")
        user32.GetAncestor.assert_called_once_with(100, 3)
        if minimised:
            user32.ShowWindow.assert_called_once_with(200, 9)
        else:
            user32.ShowWindow.assert_not_called()
        user32.SetForegroundWindow.assert_called_once_with(200)

    @pytest.mark.skipif(sys.platform != "win32", reason="window activation uses Win32")
    def test_returns_false_when_window_is_not_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        user32 = MagicMock()
        user32.FindWindowW.return_value = None
        monkeypatch.setattr(ctypes, "WinDLL", lambda name: user32)

        assert activate_window("PerutzMS Launcher") is False

        user32.SetForegroundWindow.assert_not_called()

    def test_returns_false_outside_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")

        assert activate_window("PerutzMS Launcher") is False


@pytest.mark.skipif(sys.platform != "win32", reason="windows are only found on Windows")
class TestHasVisibleWindow:
    @pytest.mark.parametrize(("style", "expected"), [(0x10000000, True), (0, False)], ids=["visible", "hidden"])
    def test_finds_the_window_of_a_child_process(self, style: int, expected: bool) -> None:
        window = f"ctypes.windll.user32.CreateWindowExW(0, 'STATIC', 'demo', {style}, -300, -300, 50, 50, 0, 0, 0, 0)"
        child = f"import ctypes, sys; assert {window}; print('open', flush=True); sys.stdin.read()"
        parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
        with subprocess.Popen(
            [sys.executable, "-c", parent], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
        ) as process:
            assert process.stdout is not None
            assert process.stdout.readline() == "open\n"

            assert has_visible_window(process.pid) is expected

            process.communicate()


class TestSetApplicationId:
    @pytest.mark.skipif(sys.platform != "win32", reason="the ID exists only on Windows")
    def test_windows_knows_the_id_of_the_process(self) -> None:
        set_application_id()

        value = ctypes.c_wchar_p()
        assert ctypes.WinDLL("shell32").GetCurrentProcessExplicitAppUserModelID(ctypes.byref(value)) == 0
        assert value.value == "perutzms.perutzms-launcher"


class TestAnimationsEnabled:
    @pytest.mark.skipif(sys.platform != "win32", reason="the setting is read with Win32")
    @pytest.mark.parametrize("enabled", [False, True])
    def test_returns_the_windows_setting(self, monkeypatch: pytest.MonkeyPatch, enabled: bool) -> None:
        def read_setting(_action: int, _parameter: int, result, _flags: int) -> bool:
            result._obj.value = enabled
            return True

        user32 = MagicMock()
        user32.SystemParametersInfoW.side_effect = read_setting
        monkeypatch.setattr(ctypes, "WinDLL", lambda name: user32)

        assert animations_enabled() is enabled

    def test_returns_true_outside_windows(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(sys, "platform", "linux")

        assert animations_enabled() is True


class TestShowMessageBox:
    @pytest.mark.skipif(sys.platform != "win32", reason="message box uses Win32")
    @pytest.mark.parametrize(
        ("error", "expected_flags"),
        [(False, 0x30 | 0x10000 | 0x40000), (True, 0x10 | 0x10000 | 0x40000)],
    )
    def test_opens_windows_message_box(self, monkeypatch: pytest.MonkeyPatch, error: bool, expected_flags: int) -> None:
        user32 = MagicMock()
        monkeypatch.setattr(ctypes, "WinDLL", lambda name: user32)

        show_message_box("PerutzMS Launcher", "Something happened.", error=error)

        user32.MessageBoxW.assert_called_once_with(None, "Something happened.", "PerutzMS Launcher", expected_flags)

    def test_logs_outside_windows(self, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
        monkeypatch.setattr(sys, "platform", "linux")

        show_message_box("PerutzMS Launcher", "Something happened.", error=True)

        assert "PerutzMS Launcher: Something happened." in caplog.text
