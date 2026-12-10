"""Platform layer: everything that depends on the operating system.

This is the only module with `sys.platform` checks or Windows process flags.
"""

from __future__ import annotations

from pathlib import Path

from platformdirs import user_config_dir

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
