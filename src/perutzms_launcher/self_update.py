"""Updating the launcher itself.

The launcher can update itself only where `uv tool upgrade` would move it to the
newest version: when the running launcher is the installed `uv` tool, installed
from a package index without a version constraint.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from packaging.utils import canonicalize_name

from perutzms_launcher import DISTRIBUTION
from perutzms_launcher.installed import (
    InstalledTool,
    InstalledTools,
    read_installed_tools,
)


def find_update() -> InstalledTool | None:
    """Return the installed launcher if a newer version of it is available.

    Asks `uv tool list --outdated`. Without network and without a cached answer,
    `uv` either leaves the launcher out, which gives None, or fails.

    Returns:
        The installed tool of the running launcher, with the newer version in
        `latest`. None if the launcher is up to date, if the running launcher is
        not the installed tool, or if it was installed with a version constraint,
        from git or from a folder, which `uv tool upgrade` would not move to the
        newest version.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If `uv tool list` fails, for example without network, or its
            output cannot be read.
    """
    tool = running_launcher(read_installed_tools(outdated=True))
    if tool is None or tool.requirement is not None or tool.latest is None:
        return None
    return tool


def running_launcher(installed: InstalledTools) -> InstalledTool | None:
    """Return the installed tool of the launcher if it is the launcher that runs.

    The running launcher is the installed tool if it runs in the tool's
    environment. A launcher that runs from elsewhere, such as a developer's copy,
    must not update or register the installed one.

    Args:
        installed: The installed tools.

    Returns:
        The installed tool of the launcher, or None if the launcher is not
        installed as a `uv` tool or the running launcher is another copy.
    """
    for tool in installed.tools.values():
        if canonicalize_name(tool.name) == DISTRIBUTION:
            return tool if _runs_in(tool.directory) else None
    return None


def _runs_in(environment: Path) -> bool:
    try:
        return os.path.samefile(sys.prefix, environment)
    except OSError:
        return False
