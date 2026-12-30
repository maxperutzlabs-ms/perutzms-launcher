"""Unit tests for the entry point of the launcher."""

from __future__ import annotations

import subprocess
import sys

import pytest
from perutzms_launcher import REPAIR_COMMAND
from perutzms_launcher.start import STARTUP_FAILED_EXIT_CODE

START_WITHOUT_DEPENDENCY = """
import sys
from importlib.metadata import distribution

sys.modules[sys.argv[1]] = None
(entry_point,) = distribution("perutzms-launcher").entry_points.select(name="perutzms-launcher")
main = entry_point.load()

from perutzms_launcher import system

system.show_message_box = lambda title, message, *, error: print(message)
sys.exit(main())
"""


class TestMain:
    @pytest.mark.parametrize("dependency", ["PySide6", "packaging", "platformdirs", "tomli_w"])
    def test_shows_repair_command_when_a_dependency_is_missing(self, dependency: str) -> None:
        result = subprocess.run(
            [sys.executable, "-c", START_WITHOUT_DEPENDENCY, dependency], capture_output=True, text=True, check=False
        )

        assert result.returncode == STARTUP_FAILED_EXIT_CODE, result.stderr
        assert result.stdout.count(REPAIR_COMMAND) == 1
        assert dependency in result.stdout
