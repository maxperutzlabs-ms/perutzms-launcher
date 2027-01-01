"""Platform layer: everything that depends on the operating system.

This is the only module with `sys.platform` checks or Windows process flags.
"""

from __future__ import annotations

import errno
import logging
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from perutzms_launcher.errors import TRY_AGAIN, AutostartError

_APP_NAME = "perutzms-launcher"
_APP_AUTHOR = "perutzms"
_INSTANCE_LOCK_FILE_NAME = "instance.lock"
_LOCK_CONFLICT_ERRNOS = {errno.EACCES, errno.EDEADLK, errno.EAGAIN, errno.EWOULDBLOCK}
_GA_ROOTOWNER = 3
_SW_RESTORE = 9
_MB_OK = 0x0
_MB_ICONERROR = 0x10
_MB_ICONWARNING = 0x30
_MB_SETFOREGROUND = 0x10000
_MB_TOPMOST = 0x40000
_SPI_GETCLIENTAREAANIMATION = 0x1042
_TH32CS_SNAPPROCESS = 0x2

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
"""Registry key under `HKEY_CURRENT_USER` whose values Windows starts at sign-in.

The functions of this module read it at each call, so that tests can point it at
a test key."""

_logger = logging.getLogger(__name__)


def user_config_directory() -> Path:
    r"""Return the per-user configuration directory of the launcher without creating it.

    The location is selected by `platformdirs`. On Windows it is
    `%LOCALAPPDATA%\perutzms\perutzms-launcher`.
    """
    # Here and below, imported late so that `show_message_box()` works without it.
    from platformdirs import user_config_dir

    return Path(
        user_config_dir(appname=_APP_NAME, appauthor=_APP_AUTHOR, roaming=False)
    )


def user_log_directory() -> Path:
    r"""Return the per-user log directory of the launcher without creating it.

    The location is selected by `platformdirs`. On Windows it is
    `%LOCALAPPDATA%\perutzms\perutzms-launcher\Logs`.
    """
    from platformdirs import user_log_dir

    return Path(user_log_dir(appname=_APP_NAME, appauthor=_APP_AUTHOR))


class InstanceLock:
    """A held per-user lock, taken with `lock_instance()`.

    The lock is held until `release()` is called or the process ends, also when
    it crashes; the operating system then frees it, after a crash shortly after
    the process has ended. Dropping the object does not release it.
    """

    def __init__(self, descriptor: int) -> None:
        self._descriptor: int | None = descriptor

    def release(self) -> None:
        """Release the lock. Calling it again does nothing."""
        if self._descriptor is not None:
            _unlock(self._descriptor)
            os.close(self._descriptor)
            self._descriptor = None


def lock_instance() -> InstanceLock | None:
    """Take the per-user lock that only one process at a time can hold.

    The launcher holds it while it runs, and the self-update helper while it
    updates, so that only one of them runs at a time. The lock is a file in the
    user configuration directory; the directory is created if needed.

    Returns:
        The lock, or None if another process holds it.
    """
    path = user_config_directory() / _INSTANCE_LOCK_FILE_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT)
    try:
        _lock(descriptor)
    except OSError as error:
        os.close(descriptor)
        if error.errno not in _LOCK_CONFLICT_ERRNOS:
            _logger.warning("Cannot lock %s, taken as held", path, exc_info=True)
        return None
    return InstanceLock(descriptor)


def activate_window(title: str) -> bool:
    """Bring an open window with the given title to the front.

    On Windows, finds a top-level window matching `title`, follows its root
    owner so that an owned dialog resolves to the main window, restores it if
    minimised, and activates it. Always returns False outside Windows.

    Args:
        title: Exact title of the window to find.

    Returns:
        True if a matching window was found, False otherwise.
    """
    if sys.platform != "win32":
        return False
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
        user32.FindWindowW.restype = wintypes.HWND
        user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user32.GetAncestor.restype = wintypes.HWND
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        handle = user32.FindWindowW(None, title)
        if not handle:
            return False
        target = user32.GetAncestor(handle, _GA_ROOTOWNER) or handle
        if user32.IsIconic(target):
            user32.ShowWindow(target, _SW_RESTORE)
        user32.SetForegroundWindow(target)
        return True


def has_visible_window(process_id: int) -> bool:
    """Return whether a process, or one that it started, shows a window.

    The programs that `uv` installs start Python in another process, and that one
    opens the window. Windows without a size do not count. Always False outside
    Windows.

    Args:
        process_id: ID of a running process.
    """
    if sys.platform != "win32":
        return False
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        callback_type = ctypes.WINFUNCTYPE(
            wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
        )
        user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.GetWindowRect.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.RECT),
        ]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.GetWindowThreadProcessId.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.GetWindowThreadProcessId.restype = wintypes.DWORD

        processes = _process_tree(process_id)
        found = False

        def check(window: int, _: int) -> bool:
            nonlocal found
            owner, area = wintypes.DWORD(), wintypes.RECT()
            user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
            if (
                owner.value in processes
                and user32.IsWindowVisible(window)
                and user32.GetWindowRect(window, ctypes.byref(area))
            ):
                found = area.right > area.left and area.bottom > area.top
            return not found

        user32.EnumWindows(callback_type(check), 0)
        return found


def set_application_id() -> None:
    """Give the launcher a taskbar button of its own on Windows.

    Windows groups the windows of one program under one button. All tools that `uv`
    installs with the same Python run in the same program, so without an ID of its own
    the launcher would share its button and icon with them. Call it before the first
    window opens. Does nothing outside Windows.
    """
    if sys.platform != "win32":
        return
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import ctypes
        from ctypes import wintypes

        shell32 = ctypes.WinDLL("shell32")
        set_id = shell32.SetCurrentProcessExplicitAppUserModelID
        set_id.argtypes = [wintypes.LPCWSTR]
        set_id.restype = ctypes.c_long
        result = set_id(f"{_APP_AUTHOR}.{_APP_NAME}")
        if result != 0:
            _logger.warning("Cannot set the application ID: %#x", result & 0xFFFFFFFF)


def show_message_box(title: str, message: str, *, error: bool = False) -> None:
    """Show a message box without Qt.

    On Windows, opens a native modal message box with an OK button. Outside
    Windows, logs the message instead.

    Args:
        title: Title of the message box.
        message: Text shown in the message box.
        error: If True, shows an error icon. Otherwise, shows a warning icon.
            Defaults to False.
    """
    if sys.platform != "win32":
        _logger.log(
            logging.ERROR if error else logging.WARNING, "%s: %s", title, message
        )
        return
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.MessageBoxW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.UINT,
        ]
        user32.MessageBoxW.restype = ctypes.c_int
        flags = (
            _MB_OK
            | (_MB_ICONERROR if error else _MB_ICONWARNING)
            | _MB_SETFOREGROUND
            | _MB_TOPMOST
        )
        user32.MessageBoxW(None, message, title, flags)


def animations_enabled() -> bool:
    """Return whether programs may show animations.

    On Windows, users switch them off with "Animation effects" in the
    accessibility settings. True if the setting cannot be read, and always True
    outside Windows.
    """
    if sys.platform != "win32":
        return True
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        user32.SystemParametersInfoW.argtypes = [
            wintypes.UINT,
            wintypes.UINT,
            wintypes.LPVOID,
            wintypes.UINT,
        ]
        user32.SystemParametersInfoW.restype = wintypes.BOOL
        enabled = wintypes.BOOL(True)
        user32.SystemParametersInfoW(
            _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
        )
        return bool(enabled.value)


def autostart_available() -> bool:
    """Return whether the launcher can be started at sign-in on this platform.

    Only Windows is supported, through a value in the `RUN_KEY` registry key.
    """
    return sys.platform == "win32"


def autostart_enabled() -> bool:
    """Return whether the launcher is started at sign-in.

    It is if the launcher's value exists in the `RUN_KEY` registry key, whatever
    program it names. A key that cannot be read is logged and taken as off.
    Always False where autostart is not available.
    """
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                winreg.QueryValueEx(key, _APP_NAME)
        except FileNotFoundError:
            return False
        except OSError:
            _logger.warning("Cannot read the autostart value", exc_info=True)
            return False
        return True
    return False


def enable_autostart(executable: Path) -> None:
    """Start the launcher at sign-in.

    Writes the launcher's value in the `RUN_KEY` registry key, replacing an
    existing one. The value is a command line: the path in double quotes, since
    it may contain spaces.

    Args:
        executable: The launcher's executable.

    Raises:
        NotImplementedError: If autostart is not available.
        AutostartError: If the value cannot be written.
    """
    if sys.platform != "win32":
        raise NotImplementedError("Autostart is available only on Windows.")
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import winreg

        try:
            with winreg.CreateKeyEx(
                winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.SetValueEx(key, _APP_NAME, 0, winreg.REG_SZ, f'"{executable}"')
        except OSError as error:
            _logger.warning("Cannot write the autostart value", exc_info=True)
            raise AutostartError(
                f"The launcher could not be set to start when you sign in. {TRY_AGAIN}"
            ) from error


def disable_autostart() -> None:
    """Stop starting the launcher at sign-in.

    Removes the launcher's value from the `RUN_KEY` registry key, if it exists.

    Raises:
        NotImplementedError: If autostart is not available.
        AutostartError: If the value cannot be removed.
    """
    if sys.platform != "win32":
        raise NotImplementedError("Autostart is available only on Windows.")
    else:  # Lets type checkers on other platforms skip the Windows-only code.
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                winreg.DeleteValue(key, _APP_NAME)
        except FileNotFoundError:
            return
        except OSError as error:
            _logger.warning("Cannot remove the autostart value", exc_info=True)
            raise AutostartError(
                "The launcher could not be stopped from starting when you sign in. "
                f"{TRY_AGAIN}"
            ) from error


def find_uv() -> Path | None:
    r"""Return the path of the `uv` executable, or None if it is not found.

    Searches the `PATH` first, then the folders that uv's installation methods
    use, because the launcher may start with a reduced `PATH`, for example at
    sign-in. The folders, in this order: `UV_INSTALL_DIR`, `XDG_BIN_HOME`,
    `XDG_DATA_HOME\..\bin` and `~\.local\bin` (standalone installer, see uv's
    storage reference), `~\.cargo\bin` (standalone installer before uv 0.5),
    and on Windows `%LOCALAPPDATA%\Microsoft\WinGet\Links` (WinGet).
    """
    found = shutil.which("uv") or shutil.which(
        "uv", path=os.pathsep.join(str(path) for path in _uv_install_directories())
    )
    return None if found is None else Path(found)


def is_installed_with_winget(executable: Path) -> bool:
    r"""Return whether WinGet installed a program for the current user.

    This is the case if the program is below `%LOCALAPPDATA%\Microsoft\WinGet`:
    in `Links`, or in `Packages` where WinGet could not create a link.

    Args:
        executable: The program file.
    """
    directory = _winget_directory()
    return directory is not None and executable.is_relative_to(directory)


def is_in_use(path: Path) -> bool:
    """Return whether a program file is in use, because the program is running.

    Windows does not allow writing to the file of a running program, so the file
    is opened for writing, without changing it. A file that does not exist is not
    in use. Always False outside Windows, where the files of a running program
    can be replaced.

    Args:
        path: The program file.
    """
    if sys.platform != "win32":
        return False
    try:
        with path.open("r+b"):
            return False
    except FileNotFoundError:
        return False
    except PermissionError:
        return True


def hidden_process_flags() -> int:
    """Return the process creation flags that start a program without a console window.

    Pass the result as `creationflags` to `subprocess`. It is 0 outside Windows.
    """
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def process_tree_options() -> dict[str, Any]:
    """Return the `subprocess.Popen` options that `kill_process_tree()` relies on.

    Outside Windows, the process starts in a session of its own, so that its
    children can be stopped together with it. On Windows, no option is needed.
    """
    if sys.platform == "win32":
        return {}
    return {"start_new_session": True}


def kill_process_tree(process: subprocess.Popen[Any]) -> None:
    """Stop a process and every process it started, without waiting for them to exit.

    Stopping only the process is not enough: a child that it started, such as
    git asking for a sign-in, would keep running and keep its output pipes open.
    Outside Windows, the process must have been started with the options of
    `process_tree_options()`.
    """
    if sys.platform == "win32":
        taskkill = Path(
            os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe"
        )
        result = subprocess.run(
            [str(taskkill), "/F", "/T", "/PID", str(process.pid)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if result.returncode != 0:
            _logger.warning(
                "taskkill exited with %s: %s", result.returncode, result.stderr
            )
        process.kill()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def _process_tree(process_id: int) -> set[int]:
    """Return the IDs of a process and of all processes that it started on Windows."""
    processes = {process_id}
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessEntry(ctypes.Structure):
            _fields_ = [
                ("dwSize", wintypes.DWORD),
                ("cntUsage", wintypes.DWORD),
                ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t),
                ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD),
                ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", wintypes.LONG),
                ("dwFlags", wintypes.DWORD),
                ("szExeFile", wintypes.WCHAR * wintypes.MAX_PATH),
            ]

        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
        kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
        for function in (kernel32.Process32FirstW, kernel32.Process32NextW):
            function.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
            function.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        children: dict[int, list[int]] = {}
        entry = ProcessEntry(dwSize=ctypes.sizeof(ProcessEntry))
        snapshot = kernel32.CreateToolhelp32Snapshot(_TH32CS_SNAPPROCESS, 0)
        if snapshot == wintypes.HANDLE(-1).value:
            return processes
        try:
            more = kernel32.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                children.setdefault(entry.th32ParentProcessID, []).append(
                    entry.th32ProcessID
                )
                more = kernel32.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            kernel32.CloseHandle(snapshot)
        waiting = [process_id]
        while waiting:
            for child in children.get(waiting.pop(), []):
                if child not in processes:
                    processes.add(child)
                    waiting.append(child)
    return processes


def _lock(descriptor: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(descriptor: int) -> None:
    if sys.platform == "win32":
        import msvcrt

        os.lseek(descriptor, 0, os.SEEK_SET)
        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
    else:
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_UN)


def _uv_install_directories() -> list[Path]:
    directories = []
    for variable in ("UV_INSTALL_DIR", "XDG_BIN_HOME"):
        if value := os.environ.get(variable):
            directories.append(Path(value))
    if value := os.environ.get("XDG_DATA_HOME"):
        directories.append(Path(value).parent / "bin")
    home = Path.home()
    directories += [home / ".local" / "bin", home / ".cargo" / "bin"]
    if (winget := _winget_directory()) is not None:
        directories.append(winget / "Links")
    return directories


def _winget_directory() -> Path | None:
    if sys.platform == "win32" and (local_app_data := os.environ.get("LOCALAPPDATA")):
        return Path(local_app_data) / "Microsoft" / "WinGet"
    return None
