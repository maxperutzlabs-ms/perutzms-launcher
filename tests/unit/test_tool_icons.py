"""Unit tests for downloading and storing the icons of the tools."""

from __future__ import annotations

from pathlib import Path

import pytest
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.tool_icons import download_icons, icon_path

LIGHT = "https://example.org/light.png"
DARK = "https://example.org/dark.png"


def png(width: int = 256, height: int = 256, content: bytes = b"picture") -> bytes:
    size = width.to_bytes(4) + height.to_bytes(4)
    return b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR" + size + content


def application(icon: str | None = LIGHT, icon_dark: str | None = LIGHT) -> ApplicationDefinition:
    return ApplicationDefinition(
        id="gui",
        name="Demo",
        entry_point="demo",
        description=None,
        visible=True,
        documentation=None,
        icon=icon,
        icon_dark=icon_dark,
    )


class TestDownloadIcons:
    def test_downloads_every_address_once(self, serve) -> None:
        requested = serve(png())

        assert download_icons([application(LIGHT, DARK), application(LIGHT, LIGHT), application(None, None)])

        assert requested == [LIGHT, DARK]
        assert icon_path(LIGHT) != icon_path(DARK)
        assert icon_path(LIGHT).read_bytes() == icon_path(DARK).read_bytes() == png()

    @pytest.mark.parametrize("changed", [True, False])
    def test_tells_whether_a_stored_picture_changed(self, serve, changed: bool) -> None:
        serve(png())
        download_icons([application()])
        content = png(content=b"new picture") if changed else png()
        serve(content)

        assert download_icons([application()]) is changed

        assert icon_path(LIGHT).read_bytes() == content

    @pytest.mark.parametrize("size", [128, 1024])
    def test_accepts_the_smallest_and_the_largest_size(self, serve, size: int) -> None:
        serve(png(size, size))

        assert download_icons([application()])

    @pytest.mark.parametrize("stored", [True, False])
    @pytest.mark.parametrize(
        "content",
        [
            OSError("no network"),
            b"<svg></svg>",
            png()[:20],
            png(256, 255),
            png(127, 127),
            png(1025, 1025),
            png(content=bytes(1_000_000)),
        ],
        ids=["no-network", "not-png", "cut-off", "not-square", "too-small", "too-large", "too-many-bytes"],
    )
    def test_unusable_download_is_logged_and_keeps_the_stored_picture(
        self, serve, caplog: pytest.LogCaptureFixture, content: bytes | Exception, stored: bool
    ) -> None:
        if stored:
            serve(png())
            download_icons([application()])
        serve(content)

        assert not download_icons([application()])

        assert LIGHT in caplog.text
        assert icon_path(LIGHT).is_file() is stored
        if stored:
            assert icon_path(LIGHT).read_bytes() == png()

    def test_picture_that_cannot_be_stored_is_logged(
        self, serve, user_config_directory: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        user_config_directory.mkdir()
        (user_config_directory / "icons").write_bytes(b"")
        serve(png())

        assert not download_icons([application()])

        assert LIGHT in caplog.text
