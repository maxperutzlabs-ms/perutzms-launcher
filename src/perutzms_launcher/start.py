"""Entry point of the launcher, which reports an installation that is damaged.

The packages that the launcher needs can be missing or broken, for example after
an update that was interrupted. So this module imports only the standard library
and launcher modules that do the same, and loads the user interface in `main()`.
"""

from __future__ import annotations

from perutzms_launcher import REPAIR_COMMAND, TITLE, system

STARTUP_FAILED_EXIT_CODE = 3
"""Exit code of a launcher that could not start and has told the user so.

Differs from 1, with which Python ends after an error that nobody has seen. The
update helper of one version starts the launcher of another version, so the value
must not change between versions."""


def main() -> int:
    """Start the launcher, or say how to repair it if it cannot be loaded.

    Returns:
        The exit code: `STARTUP_FAILED_EXIT_CODE` if the launcher cannot be
        loaded, otherwise the exit code of `ui.app.main()`.
    """
    try:
        from perutzms_launcher.ui import app

        return app.main()
    except Exception as error:
        # Not logged: no log file is open yet, and formatting the traceback imports the
        # damaged package again, which can fail before the message is shown.
        system.show_message_box(
            TITLE,
            "The launcher could not start, because its installation is damaged. "
            "Press Ctrl+C now to copy this message, then close it before running "
            f"this command in PowerShell:\n\n{REPAIR_COMMAND}\n\n"
            f"Details: {type(error).__name__}: {error}",
            error=True,
        )
        return STARTUP_FAILED_EXIT_CODE
