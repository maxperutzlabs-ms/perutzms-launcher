"""Integration tests for the uv runner with the real uv."""

from __future__ import annotations

import os
from pathlib import Path

from packaging.version import Version
from perutzms_launcher.uv import QUERY_TIMEOUT, run_uv, uv_version


class TestRealUv:
    def test_reads_the_version_of_the_installed_uv(self) -> None:
        version = uv_version()

        assert version is not None
        Version(version)

    def test_uses_the_isolated_tool_folder(self) -> None:
        result = run_uv(["tool", "dir"], timeout=QUERY_TIMEOUT)

        assert Path(result.stdout.strip()) == Path(os.environ["UV_TOOL_DIR"])
