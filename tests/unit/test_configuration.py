"""Unit tests for reading the default configuration and the user definition files."""

from __future__ import annotations

import http.client
import urllib.error
from collections.abc import Callable
from importlib.resources import files
from pathlib import Path
from typing import Self

import pytest
from perutzms_launcher.configuration import (
    accept_default_configuration,
    accepted_default_configuration_path,
    download_default_configuration,
    load_configuration,
)
from perutzms_launcher.errors import DefaultConfigurationError
from perutzms_launcher.settings import Placement, Settings, load_settings

MY_TOOL = """
[packages.my-tool]
distribution = "my-tool"
source = "pypi"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
"""


ADDRESS = "https://example.org/default_configuration.toml"
SHIPPED = files("perutzms_launcher").joinpath("default_configuration.toml").read_bytes()
XLSXPRESS_FIRST = (
    SHIPPED[SHIPPED.index(b"[packages.xlsxpress]") :] + b"\n" + SHIPPED[: SHIPPED.index(b"[packages.xlsxpress]")]
)


class FakeResponse:
    def __init__(self, content: bytes, url: str) -> None:
        self.content = content
        self.url = url

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int) -> bytes:
        return self.content[:size]


@pytest.fixture
def serve(monkeypatch: pytest.MonkeyPatch) -> Callable[..., list[str]]:
    def serve(content: bytes | Exception, final_url: str = ADDRESS) -> list[str]:
        requested: list[str] = []

        def urlopen(address: str, timeout: float) -> FakeResponse:
            requested.append(address)
            if isinstance(content, Exception):
                raise content
            return FakeResponse(content, final_url)

        monkeypatch.setattr("urllib.request.urlopen", urlopen)
        return requested

    return serve


def write_accepted(content: bytes) -> Path:
    path = accepted_default_configuration_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def user_definitions(user_config_directory: Path) -> Path:
    return user_config_directory / "definitions"


class TestLoadConfiguration:
    def test_shipped_default_configuration_is_valid_without_user_files(self) -> None:
        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        assert configuration.packages["rawtrace-qc"].applications["gui"].entry_point == "rawtrace-qc-gui"
        assert configuration.packages["xlsxpress"].applications["cli"].entry_point is None

    def test_skips_and_reports_invalid_user_file_while_others_override_default(self, user_definitions: Path) -> None:
        user_definitions.mkdir(parents=True)
        (user_definitions / "a-broken.toml").write_text("[packages.xlsxpress\n", encoding="utf-8")
        (user_definitions / "b-hide.toml").write_text(
            "[packages.rawtrace-qc.applications.gui]\nvisible = false\n", encoding="utf-8"
        )
        (user_definitions / "notes.txt").write_text("not a definition file", encoding="utf-8")

        configuration = load_configuration()

        assert configuration.packages["rawtrace-qc"].applications["gui"].visible is False
        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (user_definitions / "a-broken.toml",)

    def test_accepted_default_configuration_replaces_shipped_one(self, user_definitions: Path) -> None:
        accepted_default_configuration_path().parent.mkdir(parents=True)
        accepted_default_configuration_path().write_text(MY_TOOL, encoding="utf-8")
        user_definitions.mkdir()
        (user_definitions / "hide.toml").write_text(
            "[packages.my-tool.applications.gui]\nvisible = false\n", encoding="utf-8"
        )

        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["my-tool"]
        assert configuration.packages["my-tool"].applications["gui"].visible is False

    @pytest.mark.parametrize(
        "content",
        [MY_TOOL + 'field_of_a_newer_launcher = "x"\n', "[packages.my-tool]\n"],
        ids=["invalid", "incomplete"],
    )
    def test_reports_unusable_accepted_default_configuration_and_uses_shipped_one(self, content: str) -> None:
        path = write_accepted(content.encode())

        configuration = load_configuration()

        assert list(configuration.packages) == ["rawtrace-qc", "xlsxpress"]
        (problem,) = configuration.problems
        assert problem.paths == (path,)


class TestDownloadDefaultConfiguration:
    @pytest.mark.parametrize(
        ("content", "is_new", "needs_confirmation"),
        [
            (b"# Only a comment changed\n" + SHIPPED, False, False),
            (XLSXPRESS_FIRST, True, False),
            (SHIPPED.replace(b'name = "XlsxPress"', b'name = "Xlsx Press"'), True, False),
            (SHIPPED + MY_TOOL.encode(), True, True),
        ],
        ids=["nothing-new", "order-only", "display-field", "new-package"],
    )
    def test_compares_download_with_shipped_default_configuration(
        self, serve: Callable[..., list[str]], content: bytes, is_new: bool, needs_confirmation: bool
    ) -> None:
        serve(content)

        download = download_default_configuration(ADDRESS)

        assert (download.address, download.content) == (ADDRESS, content)
        assert download.is_new is is_new
        assert download.changes.needs_confirmation is needs_confirmation

    def test_compares_with_accepted_default_configuration(self, serve: Callable[..., list[str]]) -> None:
        write_accepted(MY_TOOL.encode())
        serve(MY_TOOL.encode())

        assert download_default_configuration(ADDRESS).is_new is False

    def test_download_equal_to_shipped_file_replaces_broken_accepted_file(
        self, serve: Callable[..., list[str]]
    ) -> None:
        write_accepted(b"[packages.my-tool]\n")
        serve(SHIPPED)

        download = download_default_configuration(ADDRESS)

        assert download.is_new is True
        assert download.changes.needs_confirmation is False

    @pytest.mark.parametrize(
        ("content", "final_url"),
        [
            (urllib.error.HTTPError(ADDRESS, 404, "Not Found", http.client.HTTPMessage(), None), ADDRESS),
            (urllib.error.URLError("getaddrinfo failed"), ADDRESS),
            (http.client.InvalidURL("nonnumeric port"), ADDRESS),
            (b"<!DOCTYPE html><html></html>", ADDRESS),
            (b'[packages.my-tool]\ndistribution = "my-tool"\n', ADDRESS),
            (b"# No packages\n", ADDRESS),
            (SHIPPED + b"#" * 1_000_000, ADDRESS),
            (SHIPPED, "http://example.org/default_configuration.toml"),
        ],
        ids=[
            "not-found",
            "no-connection",
            "invalid-response",
            "html-page",
            "incomplete",
            "no-package",
            "too-large",
            "redirect-to-http",
        ],
    )
    def test_failure_raises_and_keeps_accepted_file(
        self, serve: Callable[..., list[str]], content: bytes | Exception, final_url: str
    ) -> None:
        accepted = write_accepted(MY_TOOL.encode())
        serve(content, final_url)

        with pytest.raises(DefaultConfigurationError):
            download_default_configuration(ADDRESS)

        assert accepted.read_bytes() == MY_TOOL.encode()

    @pytest.mark.parametrize(
        "address",
        [
            "http://example.org/default_configuration.toml",
            "example.org/default_configuration.toml",
            "https://user:secret@example.org/default_configuration.toml",
            "https://raw.githubusercontent.com/org/repo/main/default_configuration.toml?token=ABC",
            "https://example.org/default_configuration.toml#tools",
            "https://example.org/Konfigüration.toml",
            "https://example.org/default configuration.toml",
            "https://example.org:abc/default_configuration.toml",
        ],
        ids=["http", "no-scheme", "credentials", "query", "fragment", "not-ascii", "space", "invalid-port"],
    )
    def test_refuses_address_without_downloading(self, serve: Callable[..., list[str]], address: str) -> None:
        requested = serve(SHIPPED)

        with pytest.raises(DefaultConfigurationError):
            download_default_configuration(address)

        assert requested == []


class TestAcceptDefaultConfiguration:
    def test_stores_download_as_it_is_and_saves_address_in_settings(self, serve: Callable[..., list[str]]) -> None:
        content = MY_TOOL.encode().replace(b"\n", b"\r\n")
        serve(content)
        download = download_default_configuration(ADDRESS)

        settings = accept_default_configuration(download, Settings(placement=Placement.BOTTOM))

        assert settings == Settings(placement=Placement.BOTTOM, default_configuration_address=ADDRESS)
        assert load_settings() == settings
        assert accepted_default_configuration_path().read_bytes() == content
        assert list(load_configuration().packages) == ["my-tool"]
