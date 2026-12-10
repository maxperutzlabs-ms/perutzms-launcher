"""Unit tests for the platform layer."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from perutzms_launcher.system import find_uv

UV_NAME = "uv.exe" if sys.platform == "win32" else "uv"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    monkeypatch.setenv("PATH", str(tmp_path / "path"))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    for variable in ("UV_INSTALL_DIR", "XDG_BIN_HOME", "XDG_DATA_HOME"):
        monkeypatch.delenv(variable, raising=False)
    return home


def make_uv(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / UV_NAME
    path.write_bytes(b"")
    path.chmod(0o755)
    return path


class TestFindUv:
    def test_prefers_uv_on_path(self, home: Path, tmp_path: Path) -> None:
        make_uv(home / ".local" / "bin")
        on_path = make_uv(tmp_path / "path")

        assert find_uv() == on_path

    def test_prefers_uv_install_dir_over_default_folder(
        self, home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        make_uv(home / ".local" / "bin")
        custom = make_uv(tmp_path / "custom")
        monkeypatch.setenv("UV_INSTALL_DIR", str(tmp_path / "custom"))

        assert find_uv() == custom

    @pytest.mark.parametrize(
        ("variable", "folder"),
        [(None, Path(".local", "bin")), (None, Path(".cargo", "bin")), ("XDG_DATA_HOME", Path("bin"))],
    )
    def test_finds_uv_in_install_folders(
        self, home: Path, monkeypatch: pytest.MonkeyPatch, variable: str | None, folder: Path
    ) -> None:
        if variable is not None:
            monkeypatch.setenv(variable, str(home / "data"))
        installed = make_uv(home / folder)

        assert find_uv() == installed

    def test_returns_none_if_uv_is_missing(self, home: Path) -> None:
        assert find_uv() is None
