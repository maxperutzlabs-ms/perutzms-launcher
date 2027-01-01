"""Unit tests for launching applications, with Python standing in for an application."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import pytest
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.errors import LaunchError
from perutzms_launcher.launch import WATCH_TIME, LaunchedApplication, launch


def application(entry_point: str | None = "demo-app") -> ApplicationDefinition:
    return ApplicationDefinition(
        id="app",
        name="Demo App",
        entry_point=entry_point,
        description=None,
        visible=True,
        documentation=None,
        icon=None,
        icon_dark=None,
    )


@pytest.fixture
def python_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Return the executables of a tool whose application is Python, running the code of `sitecustomize.py`."""
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return {"demo-app": Path(sys.executable)}


class TestLaunch:
    @pytest.mark.parametrize(
        "executables",
        [{"demo-ap": Path(sys.executable)}, {"demo-app": Path(__file__).parent / "missing" / "demo-app.exe"}],
        ids=["entry point missing", "executable missing"],
    )
    def test_raises_launch_error_if_the_executable_is_missing(self, executables: dict[str, Path]) -> None:
        with pytest.raises(LaunchError) as error_info:
            launch(application(), "demo-tool", executables)

        assert error_info.value.output_path is None

    def test_rejects_an_install_only_application(self) -> None:
        with pytest.raises(ValueError):
            launch(application(None), "demo-tool", {})

    def test_raises_launch_error_with_output_if_the_application_fails_at_once(
        self, python_app: dict[str, Path], tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        (tmp_path / "sitecustomize.py").write_text("import os\nprint('it broke', flush=True)\nos._exit(3)\n")
        caplog.set_level("WARNING", logger="perutzms_launcher.launch")

        with pytest.raises(LaunchError) as error_info:
            launch(application(), "demo-tool", python_app, early_exit_timeout=20)

        output_path = error_info.value.output_path
        assert output_path is not None
        assert "it broke" in output_path.read_text(encoding="utf-8")
        assert "  last output:\n    it broke" in caplog.records[-1].getMessage()

    @pytest.mark.parametrize("blocked", ["folder", "file"])
    def test_starts_the_application_without_a_usable_output_file(
        self, python_app: dict[str, Path], tmp_path: Path, user_log_directory: Path, blocked: str
    ) -> None:
        (tmp_path / "sitecustomize.py").write_text("import os\nprint('it broke', flush=True)\nos._exit(3)\n")
        if blocked == "folder":
            user_log_directory.write_text("")
        else:
            (user_log_directory / "applications" / "demo-app.log").mkdir(parents=True)

        with pytest.raises(LaunchError, match="stopped with an error") as error_info:
            launch(application(), "demo-tool", python_app, early_exit_timeout=20)

        assert error_info.value.output_path is None

    def test_returns_an_application_that_keeps_running(self, python_app: dict[str, Path], tmp_path: Path) -> None:
        (tmp_path / "sitecustomize.py").write_text("import time\ntime.sleep(10)\n")

        process = launch(application(), "demo-tool", python_app, early_exit_timeout=0.5).process

        try:
            assert process.poll() is None
        finally:
            process.kill()
            process.wait()

    def test_returns_as_soon_as_a_window_appears(
        self, python_app: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (tmp_path / "sitecustomize.py").write_text("import time\ntime.sleep(30)\n")
        checks = iter([False, True])
        monkeypatch.setattr("perutzms_launcher.system.has_visible_window", lambda _: next(checks))

        launched = launch(application(), "demo-tool", python_app, early_exit_timeout=20)

        try:
            assert launched.has_just_started
            assert next(checks, None) is None
        finally:
            launched.process.kill()
            launched.process.wait()
        assert not launched.has_just_started


class TestLaunchedApplication:
    @pytest.mark.parametrize(
        ("exit_code", "age", "failed"),
        [(3, WATCH_TIME - 10, True), (3, WATCH_TIME + 1, False), (0, WATCH_TIME - 10, False)],
        ids=["error within the watch time", "error after the watch time", "normal end"],
    )
    def test_find_failure_reports_only_an_error_within_the_watch_time(
        self, tmp_path: Path, exit_code: int, age: float, failed: bool
    ) -> None:
        output_path = tmp_path / "demo-app.log"
        output_path.write_text("it broke")
        process = subprocess.Popen([sys.executable, "-c", f"raise SystemExit({exit_code})"])
        process.wait()
        launched = LaunchedApplication(application(), process, output_path, time.monotonic() - age)

        error = launched.find_failure()

        assert (error is not None) == failed
        if error is not None:
            assert error.output_path == output_path

    def test_find_failure_reports_an_error_without_a_readable_output_file(self, tmp_path: Path) -> None:
        process = subprocess.Popen([sys.executable, "-c", "raise SystemExit(3)"])
        process.wait()

        launched = LaunchedApplication(application(), process, tmp_path / "missing.log", time.monotonic())

        assert launched.find_failure() is not None
