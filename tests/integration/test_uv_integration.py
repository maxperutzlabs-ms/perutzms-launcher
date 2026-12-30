"""Integration tests for the uv runner with the real uv."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from packaging.version import Version
from perutzms_launcher.installed import read_installed_tools
from perutzms_launcher.uv import QUERY_TIMEOUT, find_uv_problem, run_uv, uv_version


class TestRealUv:
    def test_reads_the_version_of_the_installed_uv(self) -> None:
        version = uv_version()

        assert version is not None
        Version(version)
        assert find_uv_problem() is None

    def test_uses_the_isolated_tool_folder(self) -> None:
        result = run_uv(["tool", "dir"], timeout=QUERY_TIMEOUT)

        assert Path(result.stdout.strip()) == Path(os.environ["UV_TOOL_DIR"])

    def test_reads_an_empty_tool_list(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("UV_TOOL_DIR", str(tmp_path))

        installed = read_installed_tools()

        assert (installed.tools, installed.broken) == ({}, ())
