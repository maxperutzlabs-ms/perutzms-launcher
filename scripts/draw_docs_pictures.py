"""Draw the pictures of the launcher that the documentation shows.

Run it on Windows from the root of the repository, after a change of the UI:

    uv run scripts/draw_docs_pictures.py

It writes every picture for the light and the dark mode to `docs/assets/pictures/` and
removes the files there that it does not draw any more. The pictures have twice the
size at which the pages show them, so that they are sharp. A page that shows a picture
gives it half of the width that the script prints.

The pictures show the real windows of the launcher with made-up installed tools. The
windows never appear on the screen. The script uses an empty user folder of its own,
starts no programs and downloads nothing, so the tools and settings of the developer
are neither changed nor shown. It stops if the launcher shows other tools than expected.

`draw_docs_video.py` draws the video with the public functions of this script.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import time
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn
from unittest.mock import Mock, patch

# These have to be set before Qt and the launcher are imported.
USER_DIRECTORY = tempfile.TemporaryDirectory(
    prefix="launcher-pictures-", ignore_cleanup_errors=True
)
os.environ["WIN_PD_OVERRIDE_LOCAL_APPDATA"] = USER_DIRECTORY.name
os.environ["UV_TOOL_DIR"] = str(Path(USER_DIRECTORY.name, "uv-tools"))
os.environ["UV_TOOL_BIN_DIR"] = str(Path(USER_DIRECTORY.name, "uv-bin"))
os.environ["QT_QPA_PLATFORM"] = "windows"
os.environ["QT_SCREEN_SCALE_FACTORS"] = "2"
os.environ.pop("QT_SCALE_FACTOR", None)

# ruff: noqa: E402
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QDialog,
    QListWidget,
    QWidget,
)

from perutzms_launcher import DISTRIBUTION, TITLE, strip, system
from perutzms_launcher.configuration import (
    DownloadedConfiguration,
    accepted_default_configuration_path,
    create_user_definitions_directory,
)
from perutzms_launcher.definitions import Level, Source, parse_definition_file
from perutzms_launcher.errors import LauncherError, UvNotFoundError
from perutzms_launcher.installed import InstalledTool, InstalledTools
from perutzms_launcher.merge import describe_changes
from perutzms_launcher.settings import DEFAULT_CONFIGURATION_ADDRESS, Settings
from perutzms_launcher.tool_icons import icon_path
from perutzms_launcher.ui import application_button
from perutzms_launcher.ui import window as window_module
from perutzms_launcher.ui.application_button import Activity
from perutzms_launcher.ui.icons import application_icon, tool_picture, window_icon
from perutzms_launcher.ui.settings_window import SettingsWindow
from perutzms_launcher.ui.window import StripWindow
from perutzms_launcher.updates import PackageUpdate, UpdateCheck

_REPOSITORY = Path(__file__).resolve().parents[1]
_OUTPUT = _REPOSITORY / "docs" / "assets" / "pictures"
_ICONS = _REPOSITORY / "tool-icons"
_ICON_ADDRESS = (
    "https://raw.githubusercontent.com/maxperutzlabs-ms/perutzms-launcher/v0.5.0/"
    "tool-icons/"
)

_TOOL_LIST = f"""
[cooldowns]
rawtrace-qc = 1
xlsxpress = 1

[packages.rawtrace-qc]
distribution = "rawtrace-qc"
source = "pypi"
extras = ["gui"]

[packages.rawtrace-qc.applications.gui]
entry_point = "rawtrace-qc-gui"
name = "RawTrace QC"
icon = "{_ICON_ADDRESS}rawtrace-qc-light.png"
icon_dark = "{_ICON_ADDRESS}rawtrace-qc-dark.png"

[packages.xlsxpress]
distribution = "xlsxpress"
source = "pypi"

[packages.xlsxpress.applications.cli]
name = "XlsxPress"
icon = "{_ICON_ADDRESS}xlsxpress-light.png"
icon_dark = "{_ICON_ADDRESS}xlsxpress-dark.png"
"""
_TOOLS = ("RawTrace QC", "XlsxPress")
_EXAMPLE_TOOL = "pycowsay"
"""The tool that the first example in `docs/add-tools.md` adds."""

RAWTRACE = InstalledTool(
    "rawtrace-qc", "0.3.0", None, ("gui",), Path("rawtrace-qc"), {}
)
_RAWTRACE_WITHOUT_EXTRA = InstalledTool(
    "rawtrace-qc", "0.3.0", None, (), Path("rawtrace-qc"), {}
)
_XLSXPRESS = InstalledTool("xlsxpress", "0.4.0", None, (), Path("xlsxpress"), {})
_NEW_LAUNCHER = InstalledTool(
    DISTRIBUTION, "0.4.0", None, (), Path(DISTRIBUTION), {}, latest="0.5.0"
)
_NO_UPDATES = UpdateCheck({}, (), None, False)

_ACCENT_COLORS = {"light": "#0067c0", "dark": "#4cc2ff"}
TITLE_BAR_HEIGHT = 32
_CORNER_RADIUS = 8
_STAGE_MARGIN = 28
DESKTOP = QRect(0, 0, 1440, 900)
"""The made-up screen, in the pixels that the launcher uses at a scaling of 100 %."""
_TASKBAR_HEIGHT = 48
_FLOATING_MARGIN = 14
_TILE_SIZE = 68
_STEP_WIDTH = 92
_STEP_DISTANCE = 24
_BADGE_RADIUS = 10


def main() -> int:
    """Draw all pictures and return the exit code."""
    start_application()
    _OUTPUT.mkdir(parents=True, exist_ok=True)
    drawn = set()
    for scheme in (Qt.ColorScheme.Light, Qt.ColorScheme.Dark):
        mode = use_color_scheme(scheme)
        for name, draw in _PICTURES.items():
            picture = draw()
            path = _OUTPUT / f"{name}-{mode}.png"
            if not picture.save(str(path)):
                raise OSError(f"{path} could not be written.")
            drawn.add(path)
            print(f"{path.name}: {picture.width()} x {picture.height()}")
    for path in set(_OUTPUT.iterdir()) - drawn:
        path.unlink()
        print(f"Removed {path.name}.")
    return 0


def start_application() -> QApplication:
    """Start Qt so that no window appears and nothing of the developer is used.

    From then on, programs cannot be started and files cannot be downloaded.
    """
    if sys.platform != "win32":
        sys.exit("The pictures show the look of Windows. Run it there.")
    if not system.user_config_directory().is_relative_to(USER_DIRECTORY.name):
        sys.exit("The launcher does not use the temporary folder.")
    application = QApplication(sys.argv[:1])
    application.setApplicationName(TITLE)
    application.setWindowIcon(window_icon())
    application.setQuitOnLastWindowClosed(False)
    keep_off_screen = _KeepOffScreen()
    application.installEventFilter(keep_off_screen)
    # `patch.object()` stops the script if the launcher no longer has the name.
    for target, name, replacement in (
        (subprocess, "Popen", _refuse),
        (urllib.request, "urlopen", _refuse),
        (window_module, "download_icons", lambda _applications: False),
        # It would take the keyboard focus from the window that the developer uses.
        (SettingsWindow, "bring_to_front", lambda _window: None),
        # The line around an icon always stops at the same place.
        (application_button, "animations_enabled", lambda: True),
        (application_button, "time", SimpleNamespace(monotonic=lambda: 0.1)),
    ):
        patch.object(target, name, replacement).start()
    _store_files()
    return application


def use_color_scheme(scheme: Qt.ColorScheme) -> str:
    """Switch to the light or the dark mode and return its name."""
    mode = "dark" if scheme is Qt.ColorScheme.Dark else "light"
    QApplication.styleHints().setColorScheme(scheme)
    process_events()
    # The default of Windows, not the color that the developer has chosen.
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Accent, QColor(_ACCENT_COLORS[mode]))
    QApplication.setPalette(palette)
    process_events()
    return mode


def _draw_strip() -> QPixmap:
    with Strip(
        RAWTRACE, _XLSXPRESS, check=_check(update="xlsxpress", new_list=True)
    ) as window:
        tool, badged = window.application_buttons
        return _on_screen_edge(
            window,
            [
                (
                    _beside(window, tool),
                    "Tool",
                    "Click to start, right-click for its menu",
                ),
                (
                    _beside_badge(window, badged),
                    "Badge",
                    "Here: a newer version is available",
                ),
                (
                    _beside(window, window.configuration_notice),
                    "Notice",
                    "Appears only if there is something to tell",
                ),
                (
                    _beside(window, window.menu_button),
                    "Menu of the strip",
                    "Updates, settings and help",
                ),
            ],
        )


def _draw_plain_strip() -> QPixmap:
    with Strip(RAWTRACE, _XLSXPRESS) as window:
        return _floating(window)


def _draw_desktop_picture() -> QPixmap:
    """Draw a whole screen at half of its size, as after the first start."""
    width, height = DESKTOP.width() // 2, DESKTOP.height() // 2
    picture, painter = _stage(width, height)
    with Strip() as window:
        painter.save()
        painter.scale(0.5, 0.5)
        draw_desktop(painter)
        position = strip_position(window)
        painter.drawPixmap(position, strip_on_desktop(window))
        painter.restore()
        line = (position.y() + window.height() // 2) // 2
        start, text_left = window.width() // 2 + 6, 96
    painter.setPen(QPen(_muted_color(), 1))
    painter.setBrush(_muted_color())
    painter.drawLine(QPointF(start, line), QPointF(text_left - 10, line))
    painter.drawEllipse(QPointF(start, line), 2, 2)
    painter.setPen(_text_color())
    painter.setFont(font(15, QFont.Weight.DemiBold))
    painter.drawText(QPoint(text_left, line - 3), "The launcher")
    painter.setPen(_muted_color())
    painter.setFont(font(13))
    painter.drawText(QPoint(text_left, line + 15), "In the middle of the left edge")
    painter.end()
    return picture


def _draw_installation() -> QPixmap:
    """Draw the icon of a tool before, during and after its installation."""
    steps = (
        ("icon-not-installed", "Not installed"),
        ("icon-changing", "Installing"),
        ("icon-installed", "Installed"),
    )
    signs = [(_SIGNS[name](), label) for name, label in steps]
    left, top = 8, 13
    distance = _STEP_WIDTH + _STEP_DISTANCE
    width = len(steps) * distance - _STEP_DISTANCE + 2 * left
    picture, painter = _stage(width, 110, _strip_color())
    painter.setFont(font(13))
    for index, (sign, label) in enumerate(signs):
        size = sign.deviceIndependentSize().toSize()
        area = QRect(left + index * distance, top, _STEP_WIDTH, size.height())
        painter.drawPixmap(area.x() + (area.width() - size.width()) // 2, top, sign)
        painter.setPen(_text_color())
        text_area = QRect(area.x(), area.bottom() + 5, area.width(), 20)
        painter.drawText(text_area, Qt.AlignmentFlag.AlignCenter, label)
        if index > 0:
            tip = QPointF(area.x() - 2, QRectF(area).center().y())
            painter.setPen(QPen(_muted_color(), 1.5))
            painter.drawLine(tip - QPointF(_STEP_DISTANCE - 4, 0), tip)
            painter.drawLine(tip - QPointF(5, 5), tip)
            painter.drawLine(tip - QPointF(5, -5), tip)
    painter.end()
    return picture


def _draw_update_card() -> QPixmap:
    check = _check(launcher=_NEW_LAUNCHER)
    with Strip(RAWTRACE, _XLSXPRESS, check=check) as window:
        return _on_screen_edge(window, flyout=window.update_card)


def _draw_strip_with_example() -> QPixmap:
    example = _read_first_example()
    with Strip(
        RAWTRACE, _XLSXPRESS, definition=example, expected=(*_TOOLS, _EXAMPLE_TOOL)
    ) as window:
        return _on_screen_edge(
            window,
            [
                (
                    _beside(window, window.application_buttons[-1]),
                    _EXAMPLE_TOOL,
                    "Not installed yet: click the icon to install it",
                )
            ],
        )


def _draw_cooldown_page() -> QPixmap:
    settings = Settings(package_cooldowns={_EXAMPLE_TOOL: 1})
    with Strip(RAWTRACE, _XLSXPRESS, settings=settings) as window:
        window.settings_action.trigger()
        pages = window.settings_window.findChild(QListWidget)
        page = window.settings_window.cooldowns
        [item] = pages.findItems(page.title, Qt.MatchFlag.MatchExactly)
        pages.setCurrentItem(item)
        return _in_window(window.settings_window)


def _draw_list_dialog() -> QPixmap:
    with Strip(RAWTRACE, _XLSXPRESS, check=_check(new_list=True)) as window:
        window.configuration_notice.click()
        [dialog] = [d for d in window.findChildren(QDialog) if d.isVisible()]
        return _in_window(dialog)


def _draw_icon(
    *tools: InstalledTool,
    broken: tuple[str, ...] = (),
    error: LauncherError | None = None,
    check: UpdateCheck = _NO_UPDATES,
    activity: Activity | None = None,
) -> QPixmap:
    """Draw the icon of the first tool in a state."""
    with Strip(*tools, broken=broken, error=error, check=check) as window:
        button = window.application_buttons[0]
        if activity is Activity.CHANGING:
            # The strip does the same while it changes a tool.
            definition = strip.refresh().applications[0].application
            picture = tool_picture(definition)
            button.setIcon(application_icon(picture, None, pale=True))
        button.show_activity(activity)
        return _without_background(button)


def _draw_notice(
    find: Callable[[StripWindow], QWidget],
    *,
    definition: str = "",
    error: LauncherError | None = None,
    check: UpdateCheck = _NO_UPDATES,
) -> QPixmap:
    # The postponed update shows only the dot and not the card.
    settings = Settings(postponed_update=_NEW_LAUNCHER.latest)
    with Strip(
        RAWTRACE,
        _XLSXPRESS,
        definition=definition,
        error=error,
        check=check,
        settings=settings,
    ) as window:
        return _without_background(find(window))


def _check(
    *,
    update: str | None = None,
    new_list: bool = False,
    launcher: InstalledTool | None = None,
) -> UpdateCheck:
    """Return the result of a check for updates.

    Args:
        update: ID of the package that has a newer version.
        new_list: If True, the list of tools has changed: it has one more tool and
            another cooldown.
        launcher: The launcher with its newer version.
    """
    download = None
    if new_list:
        text = _TOOL_LIST.replace("xlsxpress = 1", "xlsxpress = 3")
        text += _read_first_example()
        old, new = (
            parse_definition_file(content.encode(), Path("tools.toml"), Level.DEFAULT)
            for content in (_TOOL_LIST, text)
        )
        download = DownloadedConfiguration(
            DEFAULT_CONFIGURATION_ADDRESS,
            text.encode(),
            True,
            describe_changes(old, new),
        )
    updates = {} if update is None else {update: PackageUpdate(Source.PYPI, "9.0.0")}
    return UpdateCheck(updates, (), launcher, False, download)


def _on_tile(draw: Callable[[], QPixmap]) -> QPixmap:
    """Draw an icon or a notice in the middle of a tile that looks like the strip."""
    sign = draw()
    size = sign.deviceIndependentSize().toSize()
    picture, painter = _stage(_TILE_SIZE, _TILE_SIZE, _strip_color())
    left, top = (_TILE_SIZE - size.width()) // 2, (_TILE_SIZE - size.height()) // 2
    painter.drawPixmap(left, top, sign)
    painter.end()
    return picture


_SIGNS: Mapping[str, Callable[[], QPixmap]] = {
    "icon-installed": lambda: _draw_icon(RAWTRACE),
    "icon-update": lambda: _draw_icon(RAWTRACE, check=_check(update="rawtrace-qc")),
    "icon-not-installed": lambda: _draw_icon(_XLSXPRESS),
    "icon-different": lambda: _draw_icon(_RAWTRACE_WITHOUT_EXTRA),
    "icon-damaged": lambda: _draw_icon(broken=("rawtrace-qc",)),
    "icon-unknown": lambda: _draw_icon(error=UvNotFoundError("uv is missing")),
    "icon-starting": lambda: _draw_icon(RAWTRACE, activity=Activity.STARTING),
    "icon-changing": lambda: _draw_icon(RAWTRACE, activity=Activity.CHANGING),
    "notice-list": lambda: _draw_notice(
        lambda window: window.configuration_notice, check=_check(new_list=True)
    ),
    "notice-uv": lambda: _draw_notice(
        lambda window: window.uv_notice, error=UvNotFoundError("uv is missing")
    ),
    "notice-definitions": lambda: _draw_notice(
        lambda window: window.problems_notice, definition="[packages"
    ),
    "notice-launcher": lambda: _draw_notice(
        lambda window: window.menu_button, check=_check(launcher=_NEW_LAUNCHER)
    ),
}
"""The functions that draw a single icon or notice without a background."""

_PICTURES: Mapping[str, Callable[[], QPixmap]] = {
    "strip": _draw_strip,
    "strip-plain": _draw_plain_strip,
    "desktop": _draw_desktop_picture,
    "strip-example": _draw_strip_with_example,
    "settings-cooldown": _draw_cooldown_page,
    "list-changed": _draw_list_dialog,
    "update-card": _draw_update_card,
    "installation": _draw_installation,
    **{name: partial(_on_tile, draw) for name, draw in _SIGNS.items()},
}
"""The functions that draw the pictures, by the start of the file names."""


class Strip:
    """A strip in a made-up situation, open inside a `with` block.

    Args:
        *tools: The installed tools.
        broken: Names of the broken installed tools.
        error: The error when the launcher reads the installed tools. Defaults to
            None.
        check: The result of the check for updates.
        definition: Text of a definition file of the user. Defaults to `''`, for no
            file.
        settings: The settings of the launcher. If None (default), uses the defaults.
        expected: Names of the tools that the strip has to show.

    Raises:
        RuntimeError: If the strip shows other tools, or if the launcher finds
            installed tools that are not in the strip.
    """

    def __init__(
        self,
        *tools: InstalledTool,
        broken: tuple[str, ...] = (),
        error: LauncherError | None = None,
        check: UpdateCheck = _NO_UPDATES,
        definition: str = "",
        settings: Settings | None = None,
        expected: tuple[str, ...] = _TOOLS,
    ) -> None:
        def read_installed_tools() -> InstalledTools:
            if error is not None:
                raise error
            return InstalledTools({tool.name: tool for tool in tools}, broken)

        self._check = Mock(return_value=check)
        self._patches = (
            patch.object(strip, "read_installed_tools", read_installed_tools),
            patch.object(window_module, "check_for_updates", self._check),
        )
        self._error = error
        path = create_user_definitions_directory() / "my-tools.toml"
        path.unlink(missing_ok=True)
        if definition:
            path.write_text(definition, encoding="utf-8")
        self._expected = expected
        self._window = StripWindow(settings)

    def __enter__(self) -> StripWindow:
        for replacement in self._patches:
            replacement.start()
        window = self._window
        window.show()
        window.refresh()
        wait_until(window.refresh_action.isEnabled)
        shown = tuple(b.accessibleName() for b in window.application_buttons)
        state = strip.refresh()
        others = (*(tool.name for tool in state.unreferenced), *state.broken)
        if shown != self._expected or others:
            raise RuntimeError(
                f"The launcher shows the tools {shown} and the other installed tools "
                f"{others}, but only {self._expected} are expected."
            )
        if state.uv_problem is not self._error or not self._check.called:
            raise RuntimeError("The launcher does not use the made-up installed tools.")
        return window

    def __exit__(self, *_error: object) -> None:
        for dialog in self._window.findChildren(QDialog):
            dialog.close()
        self._window.settings_window.close()
        self._window.close()
        self._window.deleteLater()
        process_events()
        for replacement in self._patches:
            replacement.stop()


class _KeepOffScreen(QObject):
    """An event filter that keeps every window off the screen.

    Qt sends the event before it shows the window. Unlike the platform `offscreen`,
    this keeps the fonts and the style of Windows.
    """

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if (
            event.type() in (QEvent.Type.Polish, QEvent.Type.Show)
            and isinstance(watched, QWidget)
            and watched.isWindow()
        ):
            watched.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        return False


def _store_files() -> None:
    """Put the list of tools and its icons where the launcher keeps downloads."""
    path = accepted_default_configuration_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_TOOL_LIST, encoding="utf-8")
    for icon in _ICONS.glob("*.png"):
        stored = icon_path(f"{_ICON_ADDRESS}{icon.name}")
        stored.parent.mkdir(exist_ok=True)
        stored.write_bytes(icon.read_bytes())


def _read_first_example() -> str:
    page = (_REPOSITORY / "docs" / "add-tools.md").read_text(encoding="utf-8")
    example = page.partition("```toml\n")[2].partition("```")[0]
    return textwrap.dedent(example)


def process_events() -> None:
    deadline = time.monotonic() + 0.05
    while time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.005)


def wait_until(condition: Callable[[], bool]) -> None:
    """Let the launcher work until a condition is met, at most 10 seconds."""
    deadline = time.monotonic() + 10
    while not condition():
        if time.monotonic() > deadline:
            raise TimeoutError("The launcher is not ready after 10 seconds.")
        process_events()
    process_events()


def _refuse(*_arguments: object, **_options: object) -> NoReturn:
    raise RuntimeError("This script must not start programs or download files.")


def _beside(window: QWidget, widget: QWidget) -> QPoint:
    """Return the point beside the strip at the height of a widget."""
    center = widget.mapTo(window, widget.rect().center())
    return QPoint(window.width() + 6, center.y())


def _beside_badge(window: QWidget, button: QAbstractButton) -> QPoint:
    """Return the point beside the badge in the corner of an icon."""
    corner = button.rect().center() + QPoint(1, 1) * (button.iconSize().width() // 2)
    return button.mapTo(window, corner) + QPoint(5, -_BADGE_RADIUS)


def _without_background(widget: QWidget) -> QPixmap:
    picture = empty_picture(widget.width(), widget.height())
    widget.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return picture


def _floating(window: QWidget) -> QPixmap:
    """Draw only the strip, with a border and a weaker shadow than that of a window."""
    content = window.grab()
    margin = _FLOATING_MARGIN
    width, height = window.width(), window.height()
    picture = empty_picture(width + 2 * margin, height + 2 * margin)
    frame = QRectF(margin, margin, width, height)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(0.5)
    _draw_shadow(painter, frame, corner_radius=0)
    painter.setOpacity(1)
    painter.drawPixmap(margin, margin, content)
    painter.setPen(QPen(_line_color(), 1))
    painter.drawRect(frame.adjusted(0.5, 0.5, -0.5, -0.5))
    painter.end()
    return picture


def _on_screen_edge(
    window: QWidget,
    labels: Sequence[tuple[QPoint, str, str]] = (),
    flyout: QWidget | None = None,
) -> QPixmap:
    """Draw the strip at the left edge of a screen with labels or a card beside it.

    Args:
        window: The strip.
        labels: A title and an explanation for points of the strip.
        flyout: A small window that the strip shows beside itself. Defaults to None.

    Raises:
        RuntimeError: If the strip does not show the small window.
    """
    strip_picture = window.grab()
    top = _STAGE_MARGIN
    text_left = window.width() + 56
    right = window.width()
    if labels:
        metrics = QFontMetrics(font(13))
        right = text_left + max(metrics.horizontalAdvance(text) for *_, text in labels)
    if flyout is not None:
        if not flyout.isVisible():
            raise RuntimeError("The strip does not show the small window beside it.")
        flyout_position = flyout.pos() - window.pos()
        right = flyout_position.x() + flyout.width()
    picture, painter = _stage(right + _STAGE_MARGIN, window.height() + 2 * top)
    painter.setPen(QPen(_line_color(), 1))
    painter.drawPixmap(0, top, strip_picture)
    painter.drawRect(QRectF(-1, top - 0.5, window.width() + 1.5, window.height() + 1))
    if flyout is not None:
        painter.drawPixmap(flyout_position + QPoint(0, top), flyout.grab())
    for point, title, text in labels:
        line = point.y() + top
        painter.setPen(QPen(_muted_color(), 1))
        painter.setBrush(_muted_color())
        painter.drawLine(QPointF(point.x(), line), QPointF(text_left - 10, line))
        painter.drawEllipse(QPointF(point.x(), line), 2, 2)
        painter.setPen(_text_color())
        painter.setFont(font(14, QFont.Weight.DemiBold))
        painter.drawText(QPoint(text_left, line - 3), title)
        painter.setFont(font(13))
        painter.setPen(_muted_color())
        painter.drawText(QPoint(text_left, line + 15), text)
    painter.end()
    return picture


def _in_window(widget: QWidget) -> QPixmap:
    process_events()
    picture, painter = _stage(
        widget.width() + 2 * _STAGE_MARGIN,
        widget.height() + TITLE_BAR_HEIGHT + 2 * _STAGE_MARGIN,
    )
    draw_window(painter, widget, QPoint(_STAGE_MARGIN, _STAGE_MARGIN))
    painter.end()
    return picture


def draw_window(
    painter: QPainter, widget: QWidget, position: QPoint, *, resizable: bool = False
) -> None:
    """Draw a window with a title bar like that of Windows, which Qt does not draw.

    Args:
        painter: Draws on the picture.
        widget: The window.
        position: Place of its upper left corner.
        resizable: If True, the title bar also has the buttons to minimize and
            maximize the window. Defaults to False.
    """
    content = widget.grab()
    width, height = widget.width(), widget.height() + TITLE_BAR_HEIGHT
    frame = QRectF(position.x(), position.y(), width, height)
    shape = QPainterPath()
    shape.addRoundedRect(frame, _CORNER_RADIUS, _CORNER_RADIUS)
    _draw_shadow(painter, frame)
    painter.save()
    painter.setClipPath(shape)
    painter.fillPath(shape, widget.palette().window())
    painter.translate(frame.topLeft())
    painter.drawPixmap(0, TITLE_BAR_HEIGHT, content)
    icon = widget.windowIcon()
    icon.paint(painter, QRect(10, 8, 16, 16))
    painter.setPen(_text_color())
    painter.setFont(font(12))
    title = QRect(12 if icon.isNull() else 34, 0, width - 80, TITLE_BAR_HEIGHT)
    painter.drawText(title, Qt.AlignmentFlag.AlignVCenter, widget.windowTitle())
    cross = QRectF(width - 28, 11, 10, 10)
    painter.drawLine(cross.topLeft(), cross.bottomRight())
    painter.drawLine(cross.topRight(), cross.bottomLeft())
    if resizable:
        painter.drawRect(cross.translated(-46, 0))
        painter.drawLine(QPointF(width - 120, 16), QPointF(width - 110, 16))
    painter.restore()
    painter.setPen(QPen(_line_color(), 1))
    painter.drawPath(shape)


def draw_desktop(painter: QPainter) -> None:
    """Draw a made-up, empty desktop with a taskbar, as large as `DESKTOP`."""
    width, height = DESKTOP.width(), DESKTOP.height()
    dark = _is_dark()
    painter.fillRect(DESKTOP, QColor("#1d2f3a" if dark else "#dcebf0"))
    painter.setPen(Qt.PenStyle.NoPen)
    for top, color in (
        (0.45, "#1f3a47" if dark else "#cde3e9"),
        (0.68, "#21464f" if dark else "#bbdadf"),
    ):
        hill = QPainterPath(QPointF(0, height * (top + 0.2)))
        hill.cubicTo(
            QPointF(width * 0.35, height * (top + 0.25)),
            QPointF(width * 0.6, height * (top - 0.15)),
            QPointF(width, height * top),
        )
        hill.lineTo(width, height)
        hill.lineTo(0, height)
        painter.fillPath(hill, QColor(color))

    bar = QRect(0, height - _TASKBAR_HEIGHT, width, _TASKBAR_HEIGHT)
    painter.fillRect(bar, QColor("#202a30" if dark else "#eef4f6"))
    painter.fillRect(QRect(bar.topLeft(), QSize(width, 1)), _line_color())
    painter.setBrush(QColor("#4b5a63" if dark else "#c3d0d6"))
    left = width // 2 - 110
    for index in range(4):
        painter.drawRoundedRect(QRect(left + 44 * index, bar.top() + 12, 24, 24), 5, 5)
    # The launcher is running, so the taskbar shows it, too.
    icon = QRect(left + 44 * 4, bar.top() + 11, 26, 26)
    window_icon().paint(painter, icon)
    painter.setBrush(QColor(_ACCENT_COLORS["dark" if dark else "light"]))
    painter.drawRoundedRect(QRect(icon.left() + 5, bar.bottom() - 4, 16, 3), 1.5, 1.5)
    painter.setPen(_text_color())
    painter.setFont(font(12))
    painter.drawText(
        bar.adjusted(0, 0, -20, 0),
        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
        "10:30",
    )


def strip_on_desktop(window: QWidget) -> QPixmap:
    """Draw the strip with a thin line around it, as at the edge of a screen."""
    picture = window.grab()
    painter = QPainter(picture)
    painter.setPen(QPen(_line_color(), 1))
    painter.drawRect(QRectF(-1, 0.5, window.width() + 0.5, window.height() - 1))
    painter.end()
    return picture


def strip_position(window: QWidget) -> QPoint:
    """Return the place at the left edge of the desktop where the launcher is."""
    return QPoint(0, (DESKTOP.height() - _TASKBAR_HEIGHT - window.height()) // 2)


def _stage(
    width: int, height: int, background: QColor | None = None
) -> tuple[QPixmap, QPainter]:
    """Return a picture with a plain background, and a painter for it.

    Args:
        width: Width at which the pages show the picture.
        height: Height at which the pages show the picture.
        background: Color of the background. If None (default), uses the color of the
            made-up screen.
    """
    if background is None:
        background = QColor("#24323b" if _is_dark() else "#dfe8ed")
    picture = empty_picture(width, height)
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    shape = QPainterPath()
    shape.addRoundedRect(QRectF(0, 0, width, height), _CORNER_RADIUS, _CORNER_RADIUS)
    painter.setClipPath(shape)
    painter.fillPath(shape, background)
    # Half of the line is outside the shape and cut off.
    painter.setPen(QPen(_line_color(), 2))
    painter.drawPath(shape)
    return picture, painter


def _draw_shadow(
    painter: QPainter, frame: QRectF, corner_radius: int = _CORNER_RADIUS
) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, 20 if _is_dark() else 4))
    for distance in range(1, 11):
        layer = frame.adjusted(-distance, 3 - distance, distance, 3 + distance)
        radius = corner_radius + distance
        painter.drawRoundedRect(layer, radius, radius)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def empty_picture(width: int, height: int) -> QPixmap:
    """Return a transparent picture with twice as many pixels in each direction."""
    ratio = QApplication.primaryScreen().devicePixelRatio()
    if ratio != 2:
        raise RuntimeError(f"The pictures would have {ratio} times the size, not 2.")
    picture = QPixmap(2 * width, 2 * height)
    picture.setDevicePixelRatio(2)
    picture.fill(Qt.GlobalColor.transparent)
    return picture


def font(size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    font = QFont(QApplication.font())
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def _strip_color() -> QColor:
    return QApplication.palette().window().color()


def _text_color() -> QColor:
    return QColor("#f5f5f5" if _is_dark() else "#1a1a1a")


def _muted_color() -> QColor:
    return QColor("#c4d1d9" if _is_dark() else "#3e505c")


def _line_color() -> QColor:
    return QColor(255, 255, 255, 50) if _is_dark() else QColor(0, 0, 0, 50)


def _is_dark() -> bool:
    return QApplication.styleHints().colorScheme() is Qt.ColorScheme.Dark


if __name__ == "__main__":
    sys.exit(main())
