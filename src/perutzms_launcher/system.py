"""Platform layer: everything that depends on the operating system.

This is the only module with `sys.platform` checks or Windows process flags.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from platformdirs import user_config_dir, user_log_dir

_APP_NAME = "perutzms-launcher"
_APP_AUTHOR = "perutzms"


def user_config_directory() -> Path:
    r"""Return the per-user configuration directory of the launcher without creating it.

    The location is selected by `platformdirs`. On Windows it is
    `%LOCALAPPDATA%\perutzms\perutzms-launcher`.
    """
    return Path(
        user_config_dir(appname=_APP_NAME, appauthor=_APP_AUTHOR, roaming=False)
    )


def user_log_directory() -> Path:
    r"""Return the per-user log directory of the launcher without creating it.

    The location is selected by `platformdirs`. On Windows it is
    `%LOCALAPPDATA%\perutzms\perutzms-launcher\Logs`.
    """
    return Path(user_log_dir(appname=_APP_NAME, appauthor=_APP_AUTHOR))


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


def hidden_process_flags() -> int:
    """Return the process creation flags that start a program without a console window.

    Pass the result as `creationflags` to `subprocess`. It is 0 outside Windows.
    """
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


def _uv_install_directories() -> list[Path]:
    directories = []
    for variable in ("UV_INSTALL_DIR", "XDG_BIN_HOME"):
        if value := os.environ.get(variable):
            directories.append(Path(value))
    if value := os.environ.get("XDG_DATA_HOME"):
        directories.append(Path(value).parent / "bin")
    home = Path.home()
    directories += [home / ".local" / "bin", home / ".cargo" / "bin"]
    if sys.platform == "win32" and (local_app_data := os.environ.get("LOCALAPPDATA")):
        directories.append(Path(local_app_data) / "Microsoft" / "WinGet" / "Links")
    return directories
