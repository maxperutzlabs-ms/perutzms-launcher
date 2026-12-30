"""Process handling shared by the runners of `uv` and git."""

from __future__ import annotations

import logging
import os
import subprocess
import time
from collections.abc import Mapping, Sequence

from perutzms_launcher import logs, system

_NO_GIT_PROMPTS = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
_OUTPUT_AFTER_KILL_TIMEOUT = 5.0

_logger = logging.getLogger(__name__)


def run(
    command: Sequence[str],
    *,
    timeout: float,
    environment: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run a program hidden and without input, and return its decoded output.

    The program runs without a console window. Git, whether started directly or
    by the program, may not ask for a sign-in: it uses only stored credentials,
    and fails at once without them. The output is decoded as UTF-8, whatever the
    Python's default encoding is. Every call is logged with its exit code,
    duration and output. An exit code other than 0 is not an error here.

    Args:
        command: The executable followed by its arguments.
        timeout: Seconds after which the program is stopped, together with every
            process it started.
        environment: Environment variables to set for this call only. They
            replace variables of the same name in the launcher's environment,
            but cannot turn the sign-in prompts of git back on.

    Returns:
        The completed process, with the decoded standard output and error.

    Raises:
        OSError: If the program cannot be started.
        subprocess.TimeoutExpired: If the program exceeds the timeout. Its
            `output` and `stderr` hold what the program wrote until then.
    """
    command = list(command)
    start = time.monotonic()
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, **(environment or {}), **_NO_GIT_PROMPTS},
            creationflags=system.hidden_process_flags(),
            **system.process_tree_options(),
        )
    except OSError as error:
        _logger.warning(
            "Could not be started (%s): %s", error, subprocess.list2cmdline(command)
        )
        raise

    with process:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired as error:
            system.kill_process_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=_OUTPUT_AFTER_KILL_TIMEOUT)
            except subprocess.TimeoutExpired:
                _logger.warning(
                    "A process started by %s still holds its output.", command[0]
                )
                stdout, stderr = "", ""
            _log_call(command, None, time.monotonic() - start, stdout, stderr)
            raise subprocess.TimeoutExpired(command, timeout, stdout, stderr) from error

    _log_call(command, process.returncode, time.monotonic() - start, stdout, stderr)
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _log_call(
    command: list[str],
    returncode: int | None,
    duration: float,
    stdout: str,
    stderr: str,
) -> None:
    outcome = "Timed out" if returncode is None else f"Exited with {returncode}"
    headline = f"{outcome} after {duration:.1f} s: {subprocess.list2cmdline(command)}"
    _logger.log(
        logging.INFO if returncode == 0 else logging.WARNING,
        "%s",
        logs.format_entry(headline, ("stdout", stdout), ("stderr", stderr)),
    )
