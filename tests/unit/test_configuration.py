"""Unit tests for reading the default configuration and the user definition files."""

from __future__ import annotations

import http.client
import logging
import urllib.error
from collections.abc import Callable
from pathlib import Path

import pytest
from perutzms_launcher.configuration import (
    accept_default_configuration,
    accepted_default_configuration_path,
    download_default_configuration,
    load_configuration,
    load_shipped_default_configuration,
)
from perutzms_launcher.errors import DefaultConfigurationError
from perutzms_launcher.settings import DEFAULT_CONFIGURATION_ADDRESS, Placement, Settings, load_settings

MY_TOOL = """
[packages.my-tool]
distribution = "my-tool"
source = "pypi"

[packages.my-tool.applications.gui]
entry_point = "my-tool-gui"
name = "My Tool"
"""


ADDRESS = "https://example.org/default_configuration.toml"
TEST_DEFAULT = (Path(__file__).parents[1] / "data" / "default_configuration.toml").read_bytes()
XLSXPRESS_FIRST = (
    TEST_DEFAULT[TEST_DEFAULT.index(b"[packages.xlsxpress]") :]
    + b"\n"
    + TEST_DEFAULT[: TEST_DEFAULT.index(b"[packages.xlsxpress]")]
)


def write_accepted(content: bytes) -> Path:
    path = accepted_default_configuration_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


@pytest.fixture
def user_definitions(user_config_directory: Path) -> Path:
    return user_config_directory / "definitions"


class TestLoadConfiguration:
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
        accepted_default_configuration_path().write_text(MY_TOOL + "[cooldowns]\nmy-library = 1\n", encoding="utf-8")
        user_definitions.mkdir()
        (user_definitions / "hide.toml").write_text(
            "[packages.my-tool.applications.gui]\nvisible = false\n", encoding="utf-8"
        )

        configuration = load_configuration()

        assert configuration.problems == ()
        assert list(configuration.packages) == ["my-tool"]
        assert configuration.packages["my-tool"].applications["gui"].visible is False
        assert configuration.cooldowns == {"my-library": 1}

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
    def test_shipped_default_configuration_loads_and_is_usable_as_a_download(
        self, serve: Callable[..., list[str]]
    ) -> None:
        shipped = load_shipped_default_configuration()
        serve(shipped.path.read_bytes())

        download_default_configuration(ADDRESS)

    @pytest.mark.parametrize(
        ("content", "is_new", "needs_confirmation"),
        [
            (b"# Only a comment changed\n" + TEST_DEFAULT, False, False),
            (XLSXPRESS_FIRST, True, False),
            (TEST_DEFAULT.replace(b'name = "XlsxPress"', b'name = "Xlsx Press"'), True, False),
            (TEST_DEFAULT + MY_TOOL.encode(), True, True),
            (TEST_DEFAULT + b"\n[cooldowns]\nmy-library = 1\n", True, True),
        ],
        ids=["nothing-new", "order-only", "display-field", "new-package", "cooldown"],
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
        serve(TEST_DEFAULT)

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
            (TEST_DEFAULT + b"#" * 1_000_000, ADDRESS),
            (TEST_DEFAULT, "http://example.org/default_configuration.toml"),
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
        ("content", "expected"),
        [
            (
                b'[packages.my-tool]\ndistribution = "my-tool"\n',
                ("'source'", "checked the file as the default configuration"),
            ),
            (b"<!DOCTYPE html><html></html>", ("Raw", "syntax error")),
            (b"\xff\xfe", ("Raw", "UTF-8")),
        ],
        ids=["toml-problem", "html-page", "not-utf8"],
    )
    def test_names_the_reason_and_keeps_raw_hint_when_not_toml(
        self, serve: Callable[..., list[str]], content: bytes, expected: tuple[str, ...]
    ) -> None:
        serve(content)

        with pytest.raises(DefaultConfigurationError) as exc_info:
            download_default_configuration(ADDRESS)

        message = str(exc_info.value)
        assert all(text in message for text in expected)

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
        requested = serve(TEST_DEFAULT)

        with pytest.raises(DefaultConfigurationError):
            download_default_configuration(address)

        assert requested == []


class TestAcceptDefaultConfiguration:
    def test_stores_download_as_it_is_and_saves_address_in_settings(
        self, serve: Callable[..., list[str]], caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level(logging.INFO)
        content = MY_TOOL.encode().replace(b"\n", b"\r\n")
        serve(content)
        download = download_default_configuration(ADDRESS)

        settings = accept_default_configuration(download, Settings(placement=Placement.BOTTOM))

        assert settings == Settings(Placement.BOTTOM, ADDRESS, DEFAULT_CONFIGURATION_ADDRESS)
        assert load_settings() == settings
        assert accepted_default_configuration_path().read_bytes() == content
        assert list(load_configuration().packages) == ["my-tool"]
        assert "(package 'my-tool'), new: Installs" in caplog.text

    def test_address_that_cannot_be_saved_keeps_the_list_in_use(
        self, serve: Callable[..., list[str]], user_config_directory: Path
    ) -> None:
        serve(MY_TOOL.encode())
        download = download_default_configuration(ADDRESS)
        (user_config_directory / "settings.toml").mkdir(parents=True)

        with pytest.raises(DefaultConfigurationError):
            accept_default_configuration(download, Settings())

        assert not accepted_default_configuration_path().exists()

    @pytest.mark.parametrize("address", [ADDRESS, None], ids=["own-address", "shipped-address"])
    def test_same_address_does_not_need_the_settings_file(
        self, serve: Callable[..., list[str]], user_config_directory: Path, address: str | None
    ) -> None:
        serve(MY_TOOL.encode())
        settings = Settings(default_configuration_address=address)
        download = download_default_configuration(settings.default_configuration_address_in_use)
        (user_config_directory / "settings.toml").mkdir(parents=True)

        assert accept_default_configuration(download, settings) == settings

        assert accepted_default_configuration_path().read_bytes() == MY_TOOL.encode()

    def test_address_is_saved_before_a_list_that_cannot_be_stored(self, serve: Callable[..., list[str]]) -> None:
        serve(MY_TOOL.encode())
        download = download_default_configuration(ADDRESS)
        accepted_default_configuration_path().mkdir(parents=True)

        with pytest.raises(DefaultConfigurationError):
            accept_default_configuration(download, Settings())

        assert load_settings().default_configuration_address == ADDRESS
