"""Unit tests for the package foundation."""

from __future__ import annotations

import subprocess
import sys

from perutzms_launcher import __version__

IMPORT_CORE_MODULES = """
import importlib, pkgutil, sys

def import_all(package):
    for module in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
        if module.name != "perutzms_launcher.ui":
            imported = importlib.import_module(module.name)
            if module.ispkg:
                import_all(imported)

import_all(importlib.import_module("perutzms_launcher"))
print(sorted(name for name in sys.modules if name.startswith("perutzms_launcher")))
assert "PySide6" not in sys.modules, "a module outside perutzms_launcher.ui imports PySide6"
"""


class TestPackage:
    def test_package_exposes_a_version(self) -> None:
        assert __version__

    def test_modules_outside_ui_import_without_pyside6(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", IMPORT_CORE_MODULES], capture_output=True, text=True, check=False
        )

        assert result.returncode == 0, result.stderr
        assert "perutzms_launcher.definitions" in result.stdout
