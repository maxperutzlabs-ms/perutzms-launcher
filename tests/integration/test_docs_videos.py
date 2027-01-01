from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "get_docs_videos.py"


def git(directory: Path, *arguments: str) -> None:
    identity = ["-c", "user.name=user", "-c", "user.email=user@example.com"]
    subprocess.run(["git", *identity, *arguments], cwd=directory, check=True, capture_output=True)


@pytest.fixture
def clone(tmp_path: Path) -> Path:
    """A repository without commits whose `origin` has `demo-v1.mp4` on the branch `media`."""
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    videos = origin / "docs" / "videos"
    videos.mkdir(parents=True)
    (videos / "demo-v1.mp4").write_bytes(b"\x00video\r\n")
    git(origin, "init", "--initial-branch=media")
    git(origin, "add", ".")
    git(origin, "commit", "--message=media")
    (clone / "docs" / "guide").mkdir(parents=True)
    git(clone, "init")
    git(clone, "remote", "add", "origin", str(origin))
    return clone


def run_script(clone: Path, page: str) -> int:
    (clone / "docs" / "guide" / "page.md").write_text(page, encoding="utf-8")
    return subprocess.run([sys.executable, str(SCRIPT)], cwd=clone, capture_output=True, check=False).returncode


def test_named_video_is_copied_unchanged(clone: Path) -> None:
    assert run_script(clone, '<video controls src="../assets/videos/demo-v1.mp4"></video>') == 0
    assert (clone / "docs" / "assets" / "videos" / "demo-v1.mp4").read_bytes() == b"\x00video\r\n"


@pytest.mark.parametrize("path", ["../assets/videos/demo-v2.mp4", "assets/videos/demo-v1.mp4"])
def test_video_missing_on_media_or_wrong_path_fails(clone: Path, path: str) -> None:
    assert run_script(clone, f'<video controls src="{path}"></video>') == 1
