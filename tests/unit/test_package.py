"""Unit tests for the package foundation."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import perutzms_launcher
import pytest
from perutzms_launcher import UNKNOWN_VERSION, __version__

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

    @pytest.mark.parametrize(
        "metadata",
        [None, b"", b"Metadata-Version: 2.4\nName: perutzms-launcher\n", bytes(100), b"Name: \xff\xfe\n"],
        ids=["missing", "empty", "truncated", "nul-bytes", "not-utf-8"],
    )
    def test_package_with_damaged_metadata_has_an_unknown_version(self, tmp_path: Path, metadata: bytes | None) -> None:
        folder = tmp_path / "perutzms_launcher-0.4.0.dist-info"
        folder.mkdir()
        if metadata is not None:
            (folder / "METADATA").write_bytes(metadata)
        source = Path(perutzms_launcher.__file__).parents[1]

        result = subprocess.run(
            [sys.executable, "-S", "-c", "import perutzms_launcher; print(perutzms_launcher.__version__)"],
            env={**os.environ, "PYTHONPATH": os.pathsep.join([str(tmp_path), str(source)])},
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.stdout.strip() == UNKNOWN_VERSION, result.stderr

    def test_modules_outside_ui_import_without_pyside6(self) -> None:
        result = subprocess.run(
            [sys.executable, "-c", IMPORT_CORE_MODULES], capture_output=True, text=True, check=False
        )

        assert result.returncode == 0, result.stderr
        assert "perutzms_launcher.definitions" in result.stdout
