"""Unit tests for launching applications, with Python standing in for an application."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from perutzms_launcher.definitions import ApplicationDefinition
from perutzms_launcher.errors import LaunchError
from perutzms_launcher.installed import InstalledTool
from perutzms_launcher.launch import launch


def application(entry_point: str | None = "demo-app") -> ApplicationDefinition:
    return ApplicationDefinition(
        id="app",
        name="Demo App",
        entry_point=entry_point,
        description=None,
        visible=True,
        documentation=None,
        icon=None,
    )


def tool(executables: dict[str, Path]) -> InstalledTool:
    return InstalledTool("demo-tool", "1.0", None, (), Path("tools") / "demo-tool", executables)


@pytest.fixture
def python_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> InstalledTool:
    """Return a tool whose application is Python, running the code of `sitecustomize.py`."""
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    return tool({"demo-app": Path(sys.executable)})


class TestLaunch:
    @pytest.mark.parametrize(
        "executables",
        [{"demo-ap": Path(sys.executable)}, {"demo-app": Path(__file__).parent / "missing" / "demo-app.exe"}],
        ids=["entry point missing", "executable missing"],
    )
    def test_raises_launch_error_if_the_executable_is_missing(self, executables: dict[str, Path]) -> None:
        with pytest.raises(LaunchError) as error_info:
            launch(application(), tool(executables))

        assert error_info.value.output_path is None

    def test_rejects_an_install_only_application(self) -> None:
        with pytest.raises(ValueError):
            launch(application(None), tool({}))

    def test_raises_launch_error_with_output_if_the_application_fails_at_once(
        self, python_app: InstalledTool, tmp_path: Path, caplog: pytest.LogCaptureFixture
    ) -> None:
        (tmp_path / "sitecustomize.py").write_text("import os\nprint('it broke', flush=True)\nos._exit(3)\n")
        caplog.set_level("WARNING", logger="perutzms_launcher.launch")

        with pytest.raises(LaunchError) as error_info:
            launch(application(), python_app, early_exit_timeout=20)

        output_path = error_info.value.output_path
        assert output_path is not None
        assert "it broke" in output_path.read_text(encoding="utf-8")
        assert "  last output:\n    it broke" in caplog.records[-1].getMessage()

    def test_returns_an_application_that_keeps_running(self, python_app: InstalledTool, tmp_path: Path) -> None:
        (tmp_path / "sitecustomize.py").write_text("import time\ntime.sleep(10)\n")

        process = launch(application(), python_app, early_exit_timeout=0.5)

        try:
            assert process.poll() is None
        finally:
            process.kill()
            process.wait()
