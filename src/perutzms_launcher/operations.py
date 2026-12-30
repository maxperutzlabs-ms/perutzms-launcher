"""Install, update, reinstall, repair and uninstall packages with `uv tool`.

Every operation that installs releases takes the release cooldowns and passes them
to `uv`. For a git package, they apply to its dependencies, not to its release tag.

Before a change to an installed tool, its program files are checked: if one of them
is in use, `ToolInUseError` is raised and nothing is changed, because `uv` would
delete the tool's packages and then fail on the running program.

A failed call raises `UvError` with a message that says what to do: for the known
git failures, for an unreachable package index, for a release held back by a
cooldown, for a package index without upload dates, for a version constraint with
no matching release, for a program file that already exists, for a damaged
installation, for files that are in use, for a timeout, and otherwise a general one.
The output of `uv` stays on the error and in the log.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from pathlib import Path

from perutzms_launcher import git, installed, system, uv
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.definitions import PackageDefinition, Source
from perutzms_launcher.errors import (
    TRY_AGAIN,
    LauncherError,
    ToolInUseError,
    UvError,
    UvTimeoutError,
)
from perutzms_launcher.installed import InstalledTool

_FILES_IN_USE = re.compile(r"\(os error (5|32)\)")
_EXECUTABLE_EXISTS = re.compile(
    r"error: Executables? already exists?: (?P<names>.+?)(?: \(use|$)", re.MULTILINE
)
_HELD_BACK = re.compile(r"filtered by `exclude-newer(-package)?`")
_NO_UPLOAD_DATE = "is missing an upload date"
_NO_SOLUTION = re.compile(
    r"No solution found when resolving|your requirements are unsatisfiable"
)
_DAMAGED = re.compile(
    r"due to missing `RECORD` file.*failed to open file `[^`]*RECORD`.*\(os error 2\)"
    r"|Failed to read metadata from installed package.*\(os error 2\)"
)
_LINE_BREAK = re.compile(r"\s*\n[\s\u2502]*")

_logger = logging.getLogger(__name__)


def install(package: PackageDefinition, *, cooldowns: Cooldowns) -> None:
    """Install a package as a `uv` tool, from its configured source.

    A git package without a `tag` is installed at its newest release tag.

    Args:
        package: Definition of the package.
        cooldowns: The release cooldowns that apply to the package and to what it
            needs.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails, or the newest release tag cannot be
            found.
    """
    _run_install(package, verb="installed", cooldowns=cooldowns, executables=())


def reinstall(
    package: PackageDefinition,
    *,
    cooldowns: Cooldowns,
    executables: Iterable[Path],
    programs: Iterable[Path],
) -> None:
    """Install a package again, for example to apply a change or repair it.

    The installed tool is replaced by one from the configured source, with the
    configured extras and version constraint. This can install an older version than
    the installed one, if a cooldown holds the installed one back. A git package
    without a `tag` is installed at its newest release tag.

    A reinstallation that failed because a file was in use can leave a tool that `uv`
    still lists, but cannot reinstall. If `uv` reports such damage, this uninstalls the
    tool and installs the package anew. It does not use `--force`, which would also
    overwrite programs of the same name that belong to other tools. If the new
    installation fails, the tool is no longer installed, and the message says so.

    Args:
        package: Definition of the package.
        cooldowns: The release cooldowns that apply to the package and to what it
            needs.
        executables: The program files of the installed tool. Nothing is changed if
            one of them is in use.
        programs: The program files of the installed tool, including its Python, as
            `InstalledTool.programs` returns them. A damaged tool is not uninstalled
            if one of them is in use.

    Raises:
        ToolInUseError: If the tool is running.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails, or the newest release tag cannot be
            found.
    """
    if package.follows_tags:
        package = replace(package, tag=_newest_tag(package, "reinstalled"))
    try:
        _run_install(
            package,
            option="--reinstall",
            verb="reinstalled",
            cooldowns=cooldowns,
            executables=executables,
        )
    except UvError as error:
        if not _DAMAGED.search(_unwrap(error.stderr)):
            raise
        _logger.warning(
            "The installation of %s is damaged, uninstalling it to install it anew",
            package.distribution,
        )
        name = package.distribution
        _run(["tool", "uninstall", name], name, "reinstalled", programs)
        _run_install(
            package,
            verb="reinstalled and is no longer installed",
            cooldowns=cooldowns,
            executables=(),
        )


def repair(package: PackageDefinition, *, cooldowns: Cooldowns) -> None:
    """Install a package again whose installed tool is broken.

    `uv` cannot reinstall every broken tool, so this passes `--force`, which
    replaces whatever is left of the tool. The tool is installed from the
    configured source, with the configured extras and version constraint. A git
    package without a `tag` is installed at its newest release tag.

    Warning:
        Use it only for a tool that `InstalledTools.broken` names. `--force` also
        overwrites programs of the same name that belong to other tools.

    Args:
        package: Definition of the package.
        cooldowns: The release cooldowns that apply to the package and to what it
            needs.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails, or the newest release tag cannot be
            found.
    """
    _run_install(
        package,
        option="--force",
        verb="reinstalled",
        cooldowns=cooldowns,
        executables=(),
    )


def uninstall(tool_name: str, *, executables: Iterable[Path]) -> None:
    """Uninstall an installed tool.

    Args:
        tool_name: Name of the tool, as `uv tool list` reports it. Works for tools
            that no configuration references, too.
        executables: The program files of the installed tool, including its
            Python, as `InstalledTool.programs` returns them. Nothing is changed
            if one of them is in use. Empty for a broken tool, whose program
            files are not known.

    Raises:
        ToolInUseError: If the tool is running.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the uninstallation fails.
    """
    _run(["tool", "uninstall", tool_name], tool_name, "uninstalled", executables)


def update(
    package: PackageDefinition, *, cooldowns: Cooldowns, executables: Iterable[Path]
) -> None:
    """Update a PyPI package that is installed as configured to its newest version.

    Never goes back to an older version. `uv` stores the cooldowns with the tool,
    and only an installation replaces them. So this installs the package again with
    `--upgrade`, because `uv tool upgrade` would keep a cooldown that no longer
    applies.

    Args:
        package: Definition of the package. An installation that differs from it is
            changed to it; use `upgrade()` to keep such an installation as it is.
        cooldowns: The release cooldowns that apply to the package and to what it
            needs.
        executables: The program files of the installed tool. Nothing is changed if
            one of them is in use.

    Raises:
        ValueError: If the package is not from PyPI.
        ToolInUseError: If the tool is running.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the update fails.
    """
    if package.source is not Source.PYPI:
        raise ValueError(f"{package.id} is not a package from PyPI.")
    _run_install(
        package,
        option="--upgrade",
        verb="updated",
        cooldowns=cooldowns,
        executables=executables,
    )


def upgrade(
    tool_name: str, *, cooldowns: Cooldowns, executables: Iterable[Path]
) -> None:
    """Upgrade an installed tool to the newest version its installation allows.

    A tool installed from a git tag stays at that tag. Cooldowns that `uv` stored
    with the tool still apply where `cooldowns` has none.

    Args:
        tool_name: Name of the tool, as `uv tool list` reports it. Works for tools
            that no configuration references, too.
        cooldowns: The release cooldowns that apply to the tool and to what it needs.
        executables: The program files of the installed tool. Nothing is changed if
            one of them is in use.

    Raises:
        ToolInUseError: If the tool is running.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the upgrade fails.
    """
    arguments = ["tool", "upgrade", *cooldowns.arguments(), tool_name]
    _run(arguments, tool_name, "updated", executables)


def update_to_newest_tag(
    package: PackageDefinition,
    installed_tag: str | None,
    *,
    cooldowns: Cooldowns,
    executables: Iterable[Path],
) -> None:
    """Reinstall a git package that follows release tags at its newest one.

    Does nothing if the installed tag is a version at least as new as the
    newest release tag, so that an update never goes back to an older version.

    Args:
        package: Definition of a git package without a `tag`.
        installed_tag: Tag that the package is installed at as configured, or
            None if it is not, for example after an installation change.
        cooldowns: The release cooldowns that apply to what the package needs.
        executables: The program files of the installed tool. Nothing is changed if
            one of them is in use.

    Raises:
        ValueError: If the package is not a git package without a `tag`.
        ToolInUseError: If the tool is running.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the installation fails, or the newest release tag cannot be
            found.
    """
    if not package.follows_tags:
        raise ValueError(f"{package.id} does not follow release tags.")
    tag = _newest_tag(package, "updated")
    if not git.is_newer_tag(tag, installed_tag):
        return
    _run_install(
        replace(package, tag=tag),
        option="--reinstall",
        verb="updated",
        cooldowns=cooldowns,
        executables=executables,
    )


def is_held_back(tool: InstalledTool, *, cooldowns: Cooldowns) -> bool:
    """Return whether a cooldown holds back the newer version of an installed tool.

    That is also the case if the new version needs a release of another package that
    is too new. `uv` tries the installation without changing the tool. If it fails
    for another reason, the result is False, because `uv` does not use a package
    index here that the user gave by hand when installing the tool.

    Args:
        tool: A tool with an `upgrade_version`, as `read_outdated_tools()` returns it
            if an update would install a newer version.
        cooldowns: The release cooldowns that apply to the tool and to what it needs.

    Raises:
        ValueError: If the tool has no `upgrade_version`.
        UvNotFoundError: If `uv` is not installed.
        UvError: If the package index does not say when releases were published, so
            that every release is held back.
    """
    if tool.upgrade_version is None:
        raise ValueError(f"No newer version of {tool.name} to update to is known.")
    extras = f"[{','.join(tool.extras)}]" if tool.extras else ""
    requirement = f"{tool.name}{extras}=={tool.upgrade_version}"
    arguments = [
        # `uv pip` also reads the uv settings of the working folder and its parents.
        "--directory",
        tool.directory.anchor,
        "pip",
        "install",
        "--dry-run",
        "--python",
        str(tool.directory),
        *cooldowns.arguments(),
        requirement,
    ]
    try:
        uv.run_uv(arguments, timeout=uv.QUERY_TIMEOUT, environment=uv.NO_RETRIES)
    except UvError as error:
        text = _unwrap(error.stderr)
        if not _HELD_BACK.search(text):
            _logger.warning("Could not check whether %s can be installed", requirement)
            return False
        if _NO_UPLOAD_DATE in text:
            raise UvError(
                _failure_message(error.stderr, tool.name, "checked for updates"),
                command=error.command,
                returncode=error.returncode,
                stdout=error.stdout,
                stderr=error.stderr,
            ) from error
        _logger.info("%s is held back by a release cooldown", requirement)
        return True
    return False


def _run_install(
    package: PackageDefinition,
    *,
    option: str | None = None,
    verb: str,
    cooldowns: Cooldowns,
    executables: Iterable[Path],
) -> None:
    if package.follows_tags:
        package = replace(package, tag=_newest_tag(package, verb))
    arguments = ["tool", "install", "--managed-python"]
    if option is not None:
        arguments.append(option)
    arguments += [*cooldowns.arguments(), _requirement(package)]
    _run(arguments, package.distribution, verb, executables)


def _newest_tag(package: PackageDefinition, verb: str) -> str:
    if package.url is None:
        raise ValueError(f"{package.id} has no git repository.")
    return git.find_release_tag(
        package.url, package.version, name=package.distribution, verb=verb
    )


def _requirement(package: PackageDefinition) -> str:
    requirement = package.distribution
    if package.extras:
        requirement += f"[{','.join(package.extras)}]"
    if package.source == Source.GIT:
        return f"{requirement} @ git+{package.url}@{package.tag}"
    if package.version is not None:
        requirement += str(package.version)
    return requirement


def _run(
    arguments: Sequence[str], name: str, verb: str, executables: Iterable[Path]
) -> None:
    for executable in executables:
        if system.is_in_use(executable):
            _logger.warning("%s not %s: %s is in use", name, verb, executable)
            raise ToolInUseError(_in_use_message(name, verb))
    try:
        uv.run_uv(arguments, timeout=uv.INSTALL_TIMEOUT)
    except UvTimeoutError as error:
        raise UvTimeoutError(
            f"{name} could not be {verb}, because it did not finish in time and was "
            f"stopped. {TRY_AGAIN}",
            command=error.command,
            returncode=error.returncode,
            stdout=error.stdout,
            stderr=error.stderr,
        ) from error
    except UvError as error:
        if error.returncode is None:
            raise
        raise UvError(
            _failure_message(error.stderr, name, verb),
            command=error.command,
            returncode=error.returncode,
            stdout=error.stdout,
            stderr=error.stderr,
        ) from error


def _failure_message(stderr: str, name: str, verb: str) -> str:
    text = _unwrap(stderr)
    if message := git.failure_message(text, name, verb):
        return message
    if uv.index_unreachable(text):
        return (
            f"{name} could not be {verb}, because the package index could not be "
            "reached. Check your network connection, then try again."
        )
    if _HELD_BACK.search(text):
        if _NO_UPLOAD_DATE in text:
            return (
                f"{name} could not be {verb}, because your package index does not "
                "say when releases were published, so the launcher's release "
                'cooldown holds them all back. To use this index, choose "Release '
                "cooldown…\" in the strip's menu and set the general cooldown to 0 "
                "days. A package with a cooldown of its own needs 0 days there, too."
            )
        return (
            f"{name} could not be {verb}, because a release that it needs is too "
            "new for the launcher's release cooldown. Try again when the release is "
            'old enough, or change the cooldown with "Release cooldown…" in the '
            "strip's menu. If that does not help, your uv settings (uv.toml) may hold "
            "the release back. The log has the details."
        )
    if _NO_SOLUTION.search(text):
        return (
            f"{name} could not be {verb}, because no release of it, or of a package "
            "it needs, fits. Check the package name and version in the definition "
            "file. The log has the details."
        )
    if match := _EXECUTABLE_EXISTS.search(stderr):
        filenames = [item.strip() for item in match["names"].split(",") if item.strip()]
        return _executable_exists_message(filenames, name, verb)
    if _DAMAGED.search(text):
        return (
            f"{name} could not be {verb}, because its installation is damaged. To "
            'repair it, right-click its icon and choose "Reinstall".'
        )
    if _FILES_IN_USE.search(text):
        return _in_use_message(name, verb)
    return f"{name} could not be {verb}. {TRY_AGAIN}"


def _unwrap(stderr: str) -> str:
    """Join the lines of `uv`'s error output.

    Some versions of `uv`, such as 0.11.33, wrap errors at 80 columns, also
    within the phrases that identify a failure, and draw a line in front of the
    wrapped text.
    """
    return _LINE_BREAK.sub(" ", stderr)


def _executable_exists_message(filenames: Sequence[str], name: str, verb: str) -> str:
    tools = _read_tools_quietly()
    owners = _find_executable_owners(filenames, tools)
    unowned = [filename for filename in filenames if filename not in owners]
    if not unowned:
        owner_names = ", ".join(dict.fromkeys(owners.values()))
        programs = ", ".join(filenames)
        return (
            f"{name} could not be {verb}, because {programs} already belong to "
            f"{owner_names}. Uninstall {owner_names} first if you want to replace "
            "it."
            if len(dict.fromkeys(owners.values())) == 1
            else f"{name} could not be {verb}, because {programs} already belong to "
            f"the installed tools {owner_names}. Uninstall them first if you want to "
            "replace them."
        )
    paths = (
        [_executable_path(filename, bin_dir) for filename in unowned]
        if (bin_dir := _read_bin_dir()) is not None
        else unowned
    )
    parts = [f"{name} could not be {verb}, because {', '.join(paths)} already exist."]
    if owners:
        owner_names = ", ".join(dict.fromkeys(owners.values()))
        owned = ", ".join(owners)
        parts.append(
            f"{owned} already belong to {owner_names}; uninstall first if you want "
            "to replace them."
        )
    broken = tools.broken if tools is not None else ()
    if broken:
        broken_names = ", ".join(broken)
        parts.append(
            f"A file may belong to the damaged tool {broken_names}; repair or "
            "uninstall it first."
            if len(broken) == 1
            else f"A file may belong to the damaged tools {broken_names}; repair or "
            "uninstall them first."
        )
    else:
        parts.append(
            "It may be left over from an earlier installation or belong to other "
            "software. Remove or rename this file, then try again."
            if len(paths) == 1
            else "They may be left over from an earlier installation or belong to "
            "other software. Remove or rename these files, then try again."
        )
    return " ".join(parts)


def _read_tools_quietly() -> installed.InstalledTools | None:
    try:
        return installed.read_installed_tools()
    except LauncherError:
        _logger.warning("Could not read installed tools to check program ownership")
        return None


def _find_executable_owners(
    filenames: Sequence[str], tools: installed.InstalledTools | None
) -> dict[str, str]:
    if tools is None:
        return {}
    owners: dict[str, str] = {}
    for filename in filenames:
        target = filename.casefold()
        for tool in tools.tools.values():
            if any(
                executable.name.casefold() == target
                for executable in tool.executables.values()
            ):
                owners[filename] = tool.name
                break
    return owners


def _read_bin_dir() -> Path | None:
    try:
        result = uv.run_uv(["tool", "dir", "--bin"], timeout=uv.QUERY_TIMEOUT)
    except LauncherError:
        _logger.warning("Could not find the uv tool bin folder")
        return None
    folder = result.stdout.strip()
    return Path(folder) if folder else None


def _executable_path(filename: str, bin_dir: Path) -> str:
    return str(bin_dir / filename)


def _in_use_message(name: str, verb: str) -> str:
    return (
        f"{name} could not be {verb}, because some of its files are in use. "
        f"Close {name} if it is running, then try again."
    )
