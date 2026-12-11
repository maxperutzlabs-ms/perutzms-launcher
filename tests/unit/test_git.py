"""Unit tests for listing the tags of a git repository, with a fake git process."""

from __future__ import annotations

import subprocess
from collections.abc import Sequence
from pathlib import Path

import pytest
from packaging.specifiers import SpecifierSet
from perutzms_launcher.errors import UvError, UvTimeoutError
from perutzms_launcher.git import QUERY_TIMEOUT, find_release_tag, list_tags, newest_release_tag

RECORDINGS = Path(__file__).parents[1] / "data" / "git-2.56.1"
URL = "https://github.com/VaasuDevanS/cowsay-python"


def fake_git(
    monkeypatch: pytest.MonkeyPatch, outcome: subprocess.CompletedProcess[str] | Exception
) -> list[tuple[list[str], dict[str, object]]]:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def run(command: Sequence[str], **options: object) -> subprocess.CompletedProcess[str]:
        calls.append((list(command), options))
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    monkeypatch.setattr("perutzms_launcher.git.shutil.which", lambda _: "git.exe")
    monkeypatch.setattr("perutzms_launcher.process.run", run)
    return calls


class TestListTags:
    def test_returns_the_tag_names_of_recorded_output(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stdout = (RECORDINGS / "ls-remote-tags.stdout").read_text(encoding="utf-8")
        stdout += "9b627e154adb29f3840a0f92229b88fbd495baf4\trefs/tags/v6.1^{}\n"
        calls = fake_git(monkeypatch, subprocess.CompletedProcess([], 0, stdout, ""))

        tags = list_tags(URL, name="cowsay", verb="installed")

        assert tags == ["v3.0", "v4.0", "v5.0", "v6.0", "v6.1"]
        assert calls == [(["git.exe", "ls-remote", "--tags", "--refs", URL], {"timeout": QUERY_TIMEOUT})]

    @pytest.mark.parametrize(
        ("outcome", "error_type", "fragment"),
        [
            (
                subprocess.CompletedProcess([], 128, "", "fatal: could not read Username for 'https://github.com'"),
                UvError,
                "could not be reached",
            ),
            (
                subprocess.CompletedProcess([], 128, "", "fatal: unable to access: Could not resolve host: github.com"),
                UvError,
                "internet connection",
            ),
            (subprocess.CompletedProcess([], 1, "", "fatal: unexpected"), UvError, "Try again"),
            (OSError("cannot start"), UvError, "could not be started"),
            (subprocess.TimeoutExpired(["git"], 15, "", ""), UvTimeoutError, "in time"),
        ],
    )
    def test_raises_an_error_for_the_user_if_git_fails(
        self,
        monkeypatch: pytest.MonkeyPatch,
        outcome: subprocess.CompletedProcess[str] | Exception,
        error_type: type[UvError],
        fragment: str,
    ) -> None:
        fake_git(monkeypatch, outcome)

        with pytest.raises(error_type) as error_info:
            list_tags(URL, name="cowsay", verb="checked for updates")

        assert str(error_info.value).startswith("cowsay could not be checked for updates")
        assert fragment in str(error_info.value)
        assert "fatal" not in str(error_info.value)

    def test_raises_an_error_for_the_user_if_git_is_not_installed(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls = fake_git(monkeypatch, subprocess.CompletedProcess([], 0, "", ""))
        monkeypatch.setattr("perutzms_launcher.git.shutil.which", lambda _: None)

        with pytest.raises(UvError, match="Git is not installed"):
            list_tags(URL, name="cowsay", verb="installed")

        assert calls == []


class TestNewestReleaseTag:
    @pytest.mark.parametrize(
        ("tags", "version", "expected"),
        [
            (["v0.9", "v0.10", "v0.4.0"], None, "v0.10"),
            (["26.0", "26.1", "v25.0"], None, "26.1"),
            (["v1.0", "v2.0rc1"], None, "v1.0"),
            (["v1.0", "v2.0rc1"], ">=2.0rc1", "v2.0rc1"),
            (["v2.0rc1", "latest"], None, "v2.0rc1"),
            (["v0.3.2", "v0.4.0"], "<0.4", "v0.3.2"),
            (["main", "v1.0@build", "release-1.0"], None, None),
            (["v0.4.0"], "<0.4", None),
        ],
        ids=[
            "numeric-order",
            "without-v",
            "final-over-pre-release",
            "pre-release-named",
            "only-pre-release",
            "constraint",
            "no-release-tag",
            "none-allowed",
        ],
    )
    def test_returns_the_newest_allowed_tag_as_listed(
        self, tags: list[str], version: str | None, expected: str | None
    ) -> None:
        assert newest_release_tag(tags, None if version is None else SpecifierSet(version)) == expected


class TestFindReleaseTag:
    def test_returns_the_newest_tag_or_raises_an_error_for_the_user(self, monkeypatch: pytest.MonkeyPatch) -> None:
        stdout = "9b627e154adb29f3840a0f92229b88fbd495baf4\trefs/tags/v6.1\n"
        fake_git(monkeypatch, subprocess.CompletedProcess(["git"], 0, stdout, ""))

        assert find_release_tag(URL, None, name="cowsay", verb="installed") == "v6.1"
        with pytest.raises(UvError, match="no release tag") as error_info:
            find_release_tag(URL, SpecifierSet("<6"), name="cowsay", verb="installed")

        assert error_info.value.stdout == stdout
