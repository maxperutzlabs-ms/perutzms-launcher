"""Unit tests for the uv runner, with Python standing in for uv."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from perutzms_launcher.errors import UvError, UvNotFoundError
from perutzms_launcher.logs import configure_logging
from perutzms_launcher.uv import INSTALL_COMMAND, MINIMUM_VERSION, QUERY_TIMEOUT, find_uv_problem, run_uv, uv_version

WINDOWS_ONLY = pytest.mark.skipif(sys.platform != "win32", reason="WinGet exists only on Windows")


@pytest.fixture
def fake_uv(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: Path(sys.executable))


def python_code(code: str) -> list[str]:
    return ["-c", f"import sys, time; {code}"]


@pytest.mark.usefixtures("fake_uv")
class TestRunUv:
    def test_returns_output_decoded_as_utf8(self) -> None:
        result = run_uv(
            python_code("sys.stdout.buffer.write('Grüße'.encode()); sys.stderr.buffer.write('µs'.encode())"),
            timeout=30,
        )

        assert (result.stdout, result.stderr) == ("Grüße", "µs")
        assert result.args[-2:] == ["--color", "never"]

    def test_sets_the_given_environment_but_keeps_git_prompts_disabled(self) -> None:
        result = run_uv(
            python_code(
                "import os; print(os.environ['GIT_TERMINAL_PROMPT'], os.environ['GCM_INTERACTIVE'], "
                "os.environ['UV_HTTP_RETRIES'])"
            ),
            timeout=30,
            environment={"UV_HTTP_RETRIES": "0", "GIT_TERMINAL_PROMPT": "1"},
        )

        assert result.stdout.split() == ["0", "never", "0"]

    def test_raises_uv_error_with_output_on_failure(self) -> None:
        with pytest.raises(UvError) as error_info:
            run_uv(python_code("print('out'); sys.exit('failed')"), timeout=30)

        assert error_info.value.returncode == 1
        assert error_info.value.stderr.strip() == "failed"
        assert "failed" not in str(error_info.value)

    @pytest.mark.parametrize("version", ["0.11.33", "0.13.13", "0.14.0"])
    def test_recognises_unreachable_package_index_on_failure(
        self, monkeypatch: pytest.MonkeyPatch, version: str
    ) -> None:
        recording = Path(__file__).parents[1] / "data" / f"uv-{version}" / "tool-list-no-network.stderr"
        stderr = recording.read_text(encoding="utf-8")
        monkeypatch.setattr(
            "perutzms_launcher.process.run",
            lambda command, **_: subprocess.CompletedProcess(command, 2, "", stderr),
        )

        with pytest.raises(UvError, match="package index") as error_info:
            run_uv(["tool", "list", "--outdated"], timeout=30)

        assert error_info.value.stderr == stderr
        assert "Failed to fetch" not in str(error_info.value)

    def test_stops_uv_and_its_children_on_timeout(self) -> None:
        child = "import subprocess; subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])"
        start = time.monotonic()

        with pytest.raises(UvError) as error_info:
            run_uv(python_code(f"{child}; time.sleep(30)"), timeout=1)

        assert error_info.value.returncode is None
        assert time.monotonic() - start < 15

    def test_rejects_a_string_of_arguments(self) -> None:
        with pytest.raises(TypeError):
            run_uv("tool list", timeout=30)

    def test_logs_each_call_to_the_log_file(self) -> None:
        log_file = configure_logging()

        run_uv(python_code("sys.stderr.write('logged' + '-stderr')"), timeout=30)

        log = log_file.read_text(encoding="utf-8")
        assert "Exited with 0 after " in log
        assert "stdout:" not in log
        assert "  stderr:\n    logged-stderr" in log

    def test_logs_multiline_output_indented_and_quotes_arguments_with_spaces(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        caplog.set_level("INFO", logger="perutzms_launcher.process")

        run_uv(python_code("print('first'); print('second'); print(sys.argv[1])") + ["two words"], timeout=30)

        message = caplog.records[-1].getMessage()
        lines = message.splitlines()
        assert lines[0].startswith("Exited with 0 after ")
        assert '"two words"' in lines[0]
        assert lines[1:] == ["  stdout:", "    first", "    second", "    two words"]

    def test_logs_call_without_output_without_empty_sections(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO", logger="perutzms_launcher.process")

        run_uv(python_code("pass"), timeout=30)

        message = caplog.records[-1].getMessage()
        assert "stdout:" not in message
        assert "stderr:" not in message

    def test_logs_timeout_as_warning(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("INFO", logger="perutzms_launcher.process")

        with pytest.raises(UvError):
            run_uv(python_code("print('before timeout', flush=True); time.sleep(10)"), timeout=2)

        record = caplog.records[-1]
        message = record.getMessage()
        assert record.levelname == "WARNING"
        assert message.startswith("Timed out after ")
        assert "  stdout:\n    before timeout" in message
        assert "stderr:" not in message

    def test_raises_uv_error_if_uv_cannot_start(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: tmp_path)

        with pytest.raises(UvError) as error_info:
            run_uv(["--version"], timeout=30)

        assert error_info.value.returncode is None

    def test_raises_uv_not_found_error_if_uv_is_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: None)

        with pytest.raises(UvNotFoundError):
            run_uv(["--version"], timeout=30)


class TestFindUvProblem:
    @pytest.fixture
    def answer(self, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], None]:
        def install(stdout: str) -> None:
            monkeypatch.setattr(
                "perutzms_launcher.process.run",
                lambda command, **_: subprocess.CompletedProcess(command, 0, stdout, ""),
            )

        return install

    @pytest.mark.usefixtures("fake_uv")
    def test_accepts_the_minimum_version(self, answer: Callable[[str], None]) -> None:
        answer(f"uv {MINIMUM_VERSION} (f213d1e48 2026-08-01)\n")

        assert find_uv_problem() is None

    @pytest.mark.parametrize(
        ("folder", "command"),
        [
            ("bin", "uv self update"),
            pytest.param("Microsoft/WinGet/Links", "winget upgrade --id astral-sh.uv", marks=WINDOWS_ONLY),
            pytest.param("Microsoft/WinGet/Packages/uv", "winget upgrade --id astral-sh.uv", marks=WINDOWS_ONLY),
        ],
    )
    def test_gives_the_command_to_update_an_old_uv(
        self,
        answer: Callable[[str], None],
        monkeypatch: pytest.MonkeyPatch,
        tmp_path: Path,
        folder: str,
        command: str,
    ) -> None:
        monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
        monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: tmp_path / folder / "uv.exe")
        answer("uv 0.11.32 (f213d1e48 2026-08-01)\n")

        problem = find_uv_problem()

        assert problem is not None
        assert "0.11.32" in problem.message
        assert MINIMUM_VERSION in problem.message
        assert problem.command == command

    def test_gives_the_install_command_if_uv_is_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: None)

        problem = find_uv_problem()

        assert problem is not None
        assert "not found" in problem.message
        assert problem.command == INSTALL_COMMAND

    @pytest.mark.usefixtures("fake_uv")
    @pytest.mark.parametrize("stdout", [None, "unexpected\n", "uv unknown\n"], ids=["timeout", "no-version", "invalid"])
    def test_reports_no_answer_if_the_version_cannot_be_read(
        self, answer: Callable[[str], None], monkeypatch: pytest.MonkeyPatch, stdout: str | None
    ) -> None:
        if stdout is None:

            def time_out(command: list[str], *, timeout: float, **_: object) -> None:
                assert timeout < QUERY_TIMEOUT
                raise subprocess.TimeoutExpired(command, timeout)

            monkeypatch.setattr("perutzms_launcher.process.run", time_out)
        else:
            answer(stdout)

        problem = find_uv_problem()

        assert problem is not None
        assert "did not answer" in problem.message


class TestUvVersion:
    @pytest.mark.parametrize(
        ("stdout", "expected"), [("uv 0.13.13 (f213d1e48 2026-12-04)\n", "0.13.13"), ("unexpected\n", None)]
    )
    def test_reads_version_from_output(
        self, monkeypatch: pytest.MonkeyPatch, stdout: str, expected: str | None
    ) -> None:
        monkeypatch.setattr(
            "perutzms_launcher.uv.run_uv", lambda arguments, **_: subprocess.CompletedProcess(arguments, 0, stdout, "")
        )

        assert uv_version() == expected

    def test_returns_none_if_uv_is_missing(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("perutzms_launcher.system.find_uv", lambda: None)

        assert uv_version() is None
