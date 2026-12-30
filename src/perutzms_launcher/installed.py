r"""The installed tools, as `uv tool list` reports them.

`uv` has no machine-readable output for its tools, so the text output of
`uv tool list --show-version-specifiers --show-extras --show-paths` is parsed. For
each tool, it has one line with the name, version, requirement, extras and folder,
followed by one line per executable:

```
rawtrace-qc v0.3.0 [required: >=0.3, <0.4] [extras: gui] (C:\...\tools\rawtrace-qc)
- rawtrace-qc-gui (C:\...\bin\rawtrace-qc-gui.exe)
```

With `--outdated`, `uv` lists only the tools for which the package index has a
newer version, and adds that version as `[latest: ...]` after the other
annotations.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from packaging.specifiers import InvalidSpecifier, SpecifierSet

from perutzms_launcher import git, logs, uv
from perutzms_launcher.cooldown import Cooldowns
from perutzms_launcher.errors import UnreadableToolListError

_ISSUES_URL = "https://github.com/maxperutzlabs-ms/perutzms-launcher/issues"

_TOOL_LINE = re.compile(
    r"(?P<name>\S+) v(?P<version>\S+)(?P<annotations>(?: \[[^\]]*\])*) \((?P<path>.*)\)"
)
_ANNOTATION = re.compile(r" \[(?P<key>[a-z-]+): *(?P<value>[^\]]*)\]")
_NAME_AT_LINE_START = re.compile(r"(?P<name>[^-\s]\S*)")
_EXECUTABLE_LINE = re.compile(r"- (?P<name>\S+) \((?P<path>.*)\)")
_BROKEN_TOOL_WARNINGS = (
    re.compile(r"warning: Ignoring malformed tool `(?P<name>[^`]+)`"),
    re.compile(r"warning: Tool `(?P<name>[^`]+)` environment not found"),
    re.compile(r"warning: Invalid environment at `(?:[^`]*[\\/])?(?P<name>[^`\\/]+)`"),
    re.compile(r"Failed find package `(?P<name>[^`]+)` in tool environment"),
)
_KNOWN_ANNOTATIONS = {"required", "extras", "latest"}

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GitRequirement:
    """A tool installed from a git repository.

    Attributes:
        url: Address of the repository, without `git+` and without the revision.
        revision: Tag, branch or commit that was installed, or None if none was
            given.
    """

    url: str
    revision: str | None


@dataclass(frozen=True)
class UrlRequirement:
    """A tool installed from another address, such as a local folder (`file:///`).

    Attributes:
        url: The address as `uv` reports it.
    """

    url: str


type Requirement = SpecifierSet | GitRequirement | UrlRequirement | None
"""What a tool was installed from: a version constraint for a package index, a
git repository, another address, or None for a package index without a constraint.
"""


@dataclass(frozen=True)
class InstalledTool:
    """A tool that `uv` has installed.

    Attributes:
        name: Name of the tool, which is the name of its package.
        version: Installed version of the package.
        requirement: What the tool was installed from.
        extras: Extras that were installed, as `uv` reports them.
        directory: Folder of the tool's environment.
        executables: Paths of the tool's executables, keyed by entry point name.
        latest: Newest version of the package on its package index, or None if
            it was not asked for. Known only for tools that `read_outdated_tools()`
            returns. It ignores the tool's version constraint, so an update may
            not install it.
    """

    name: str
    version: str
    requirement: Requirement
    extras: tuple[str, ...]
    directory: Path
    executables: Mapping[str, Path]
    latest: str | None = None

    @property
    def display_version(self) -> str:
        """The installed version as shown to the user.

        For a tool installed from a git release tag, that is the tag name as
        listed (such as `'v6.0'`). Otherwise it is `version`.
        """
        if (
            isinstance(self.requirement, GitRequirement)
            and self.requirement.revision is not None
            and git.is_release_tag(self.requirement.revision, None)
        ):
            return self.requirement.revision
        return self.version

    @property
    def programs(self) -> tuple[Path, ...]:
        """The files that are in use while the tool runs, in whichever way it runs.

        These are the executables, and the Python programs of the tool's
        environment on Windows, which can run the tool without its executables.
        The files may not exist.
        """
        scripts = self.directory / "Scripts"
        return (
            *self.executables.values(),
            scripts / "python.exe",
            scripts / "pythonw.exe",
        )

    @property
    def upgrade_version(self) -> str | None:
        """The newer version that an update installs, as far as `latest` tells.

        That is `latest` for a tool from a package index without a version
        constraint, or with one that `latest` satisfies. None if `latest` is
        unknown or the constraint excludes it, and for a tool from git or another
        address, for which `latest` is the index's version of a package with the
        same name, not a version of the tool's source.
        """
        if self.latest is None or isinstance(
            self.requirement, (GitRequirement, UrlRequirement)
        ):
            return None
        if self.requirement is not None and not self.requirement.contains(self.latest):
            return None
        return self.latest


@dataclass(frozen=True)
class InstalledTools:
    """The installed tools, and the broken tools that `uv` leaves out.

    Attributes:
        tools: Installed tools, keyed by name, in the order `uv` lists them.
        broken: Names of tools whose installation is broken, for example because
            their files are damaged or their Python was removed. `uv` leaves them
            out of the list and suggests to uninstall or reinstall them.
    """

    tools: Mapping[str, InstalledTool]
    broken: tuple[str, ...]


def read_installed_tools() -> InstalledTools:
    """Return the tools that `uv` has installed, read from `uv tool list`.

    Returns:
        The installed tools and the names of broken ones.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If `uv tool list` fails.
        UnreadableToolListError: If the output of `uv tool list` cannot be read.
    """
    return _read_tools([], environment=None)


def read_outdated_tools(cooldowns: Cooldowns) -> InstalledTools:
    """Return the installed tools for which the package index has a newer version.

    This asks the package index, or `uv`'s cache of it. Without either, `uv` leaves
    the tools out or fails. `uv` does not retry a failed request here, so that a
    check without network fails within seconds.

    Args:
        cooldowns: The release cooldowns. They apply to the tools, not to what the
            tools need, so an update may still be held back, which
            `operations.is_held_back()` finds out. Cooldowns that `uv` stored with a
            tool still apply where `cooldowns` has none.

    Returns:
        The outdated tools, with the newer version in `latest`, and the names of
        broken tools.

    Raises:
        UvNotFoundError: If `uv` is not installed.
        UvError: If `uv tool list` fails.
        UnreadableToolListError: If the output of `uv tool list` cannot be read.
    """
    return _read_tools(
        ["--outdated", *cooldowns.arguments()], environment=uv.NO_RETRIES
    )


def find_programs(output: str) -> dict[str, dict[str, Path]]:
    """Find the programs of the tools in a tool list that cannot be read completely.

    Reads only the name at the start of each tool's line and the lines of its
    programs, and skips everything else. Use the result only to start programs:
    it does not tell which version of a tool is installed, or from where.

    Args:
        output: Standard output of `uv tool list --show-paths`.

    Returns:
        The paths of the programs by entry point name, keyed by tool name. Tools
        without a readable program are left out.
    """
    programs: dict[str, dict[str, Path]] = {}
    tool_name: str | None = None
    for line in output.splitlines():
        if match := _EXECUTABLE_LINE.fullmatch(line):
            if tool_name is not None:
                programs.setdefault(tool_name, {})[match["name"]] = Path(match["path"])
        elif match := _NAME_AT_LINE_START.match(line):
            tool_name = match["name"]
    return programs


def _read_tools(
    options: Sequence[str], *, environment: Mapping[str, str] | None
) -> InstalledTools:
    result = uv.run_uv(
        [
            "tool",
            "list",
            "--show-version-specifiers",
            "--show-extras",
            "--show-paths",
            *options,
        ],
        timeout=uv.QUERY_TIMEOUT,
        environment=environment,
    )
    broken = tuple(
        match["name"]
        for line in result.stderr.splitlines()
        for pattern in _BROKEN_TOOL_WARNINGS
        if (match := pattern.match(line.strip()))
    )
    if broken:
        _logger.warning("uv reports broken tools: %s", ", ".join(broken))
    try:
        tools = _parse_tool_list(result.stdout)
    except ValueError as error:
        version = uv.uv_version()
        _logger.error(
            "%s",
            logs.format_entry(
                f"Cannot read the output of uv tool list (uv {version or 'unknown'}): "
                f"{error}",
                ("stdout", result.stdout),
            ),
        )
        known_version = (
            f"Your uv version is {version}."
            if version
            else "Your uv version is unknown."
        )
        raise UnreadableToolListError(
            "The launcher could not read the list of installed tools from uv. A newer "
            "version of the launcher may fix this: quit the launcher, then run "
            "'uv tool install --managed-python --upgrade perutzms-launcher' in "
            "PowerShell. If that does not help, please send the launcher's log "
            "file to the facility, or "
            f"report it at {_ISSUES_URL}. Issues are public, and the log file "
            "contains your Windows user name and the names and addresses of your "
            f"tools, so check it before attaching it there. {known_version}",
            command=result.args,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        ) from error
    return InstalledTools(tools=tools, broken=broken)


def _parse_tool_list(output: str) -> dict[str, InstalledTool]:
    tools: dict[str, InstalledTool] = {}
    executables: dict[str, Path] | None = None
    for line in output.splitlines():
        if not line.strip():
            continue
        if match := _EXECUTABLE_LINE.fullmatch(line):
            if executables is None:
                raise ValueError(f"executable before the first tool: {line!r}")
            executables[match["name"]] = Path(match["path"])
        elif match := _TOOL_LINE.fullmatch(line):
            annotations = _parse_annotations(match["annotations"])
            extras = annotations.get("extras")
            executables = {}
            tools[match["name"]] = InstalledTool(
                name=match["name"],
                version=match["version"],
                requirement=_parse_requirement(annotations.get("required")),
                extras=tuple(extras.split(", ")) if extras else (),
                directory=Path(match["path"]),
                executables=executables,
                latest=annotations.get("latest"),
            )
        else:
            raise ValueError(f"unknown line: {line!r}")
    return tools


def _parse_annotations(text: str) -> dict[str, str]:
    annotations = {}
    for match in _ANNOTATION.finditer(text):
        if match["key"] not in _KNOWN_ANNOTATIONS:
            raise ValueError(f"unknown annotation: {match[0]!r}")
        annotations[match["key"]] = match["value"].strip()
    if _ANNOTATION.sub("", text):
        raise ValueError(f"unknown annotation in {text!r}")
    return annotations


def _parse_requirement(value: str | None) -> Requirement:
    if not value:
        return None
    if value.startswith("git+"):
        parts = urlsplit(value.removeprefix("git+"))
        path, separator, revision = parts.path.rpartition("@")
        if not separator:
            path, revision = parts.path, None
        return GitRequirement(
            url=urlunsplit(parts._replace(path=path)), revision=revision
        )
    if "://" in value:
        return UrlRequirement(url=value)
    try:
        return SpecifierSet(value)
    except InvalidSpecifier as error:
        raise ValueError(f"unknown requirement: {value!r}") from error
