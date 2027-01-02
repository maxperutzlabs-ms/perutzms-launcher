"""Draw the video that shows how to install and start a tool with the launcher.

Run it on Windows from the root of the repository, after a change of the UI:

    uv run --with imageio-ffmpeg --with "rawtrace-qc[gui]==0.3.0" \
        scripts/draw_docs_video.py <folder>

It writes the video for the site (`.mp4`), its still picture (`.png`) and a smaller
copy for the README (`.gif`) to the folder. They belong on the branch `media`, see the
README there.

The video is not a recording of a screen. Like the pictures of
`draw_docs_pictures.py`, it shows the real windows of the launcher and of RawTrace QC,
drawn off the screen in front of a made-up desktop. The script moves the pointer, and
nothing is installed or started. The times are also made up: a real installation
takes longer, which the video says.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from importlib.metadata import version
from pathlib import Path
from subprocess import PIPE, Popen
from threading import Event
from types import SimpleNamespace
from typing import IO
from unittest.mock import Mock, patch

import draw_docs_pictures as pictures
import imageio_ffmpeg
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QDialog, QLabel, QPushButton, QToolTip, QWidget
from rawtrace_qc.environment import default_data_directory
from rawtrace_qc.gui.app import create_window

from perutzms_launcher import strip
from perutzms_launcher.installed import InstalledTools
from perutzms_launcher.ui import application_button
from perutzms_launcher.ui import window as window_module
from perutzms_launcher.ui.window import StripWindow

_NAME = "install-tool"
_TOOL = "RawTrace QC"
_SIZE = QSize(1920, 1200)
_FRAME_RATE = 30
_LINE_FRAMES = 42
"""Number of frames in which the line runs once around an icon."""

_WHOLE_SCREEN = QRectF(pictures.DESKTOP)
_STRIP_VIEW = QRectF(0, 201, 720, 450)
_QUESTION_VIEW = QRectF(0, 114, 1000, 625)
"""The part of the desktop with the strip and the question in the middle."""

_STILL_TIME = 10.8
"""Time of the still picture in seconds, when the pointer is on "Install"."""

_ENCODING = (
    "[0:v]split=3[video][small][still];"
    "[video]format=yuv420p[mp4];"
    f"[still]select='gte(t,{_STILL_TIME})'[png];"
    "[small]fps=10,scale=960:-1:flags=lanczos,split[frames][colors];"
    "[colors]palettegen=stats_mode=full[palette];"
    "[frames][palette]paletteuse=dither=none:diff_mode=rectangle[gif]"
)


def main() -> int:
    """Draw the video and return the exit code."""
    if len(sys.argv) != 2:
        print("Name the folder for the video.", file=sys.stderr)
        return 1
    output = Path(sys.argv[1], _NAME)
    output.parent.mkdir(parents=True, exist_ok=True)
    installed = version("rawtrace-qc")
    if installed != pictures.RAWTRACE.version:
        print(
            f"The launcher would show version {pictures.RAWTRACE.version} of {_TOOL}, "
            f"but its window version {installed}. Use the same version.",
            file=sys.stderr,
        )
        return 1
    # `start_application()` blocks the start of programs, except through the `Popen`
    # that this script has imported before.
    encoder = imageio_ffmpeg.get_ffmpeg_exe()
    pictures.start_application()
    pictures.use_color_scheme(Qt.ColorScheme.Light)
    with _encode(encoder, output) as frames:
        film = _Film(frames)
        _install_and_start(film)
        _show_tool(film)
    print(f"{output}.mp4: {film.seconds:.0f} seconds")
    return 0


def _install_and_start(film: _Film) -> None:
    clock = SimpleNamespace(now=0.0)
    installed, started = Event(), Event()
    tools = InstalledTools({pictures.RAWTRACE.name: pictures.RAWTRACE}, ())
    process = Mock(**{"poll.return_value": None})
    launched = Mock(process=process, is_watched=False, has_just_started=False)
    with (
        pictures.Strip() as window,
        patch.object(
            application_button, "time", SimpleNamespace(monotonic=lambda: clock.now)
        ),
        patch.object(window_module, "run_operation", lambda *_: installed.wait(60)),
        patch.object(window_module, "launch", lambda *_: started.wait(60) and launched),
    ):
        corner = pictures.strip_position(window)
        icon = corner + window.application_buttons[0].geometry().center()
        aside = QPointF(270, 560)

        def show_strip(*, moving: bool = False) -> None:
            film.strip = []
            for number in range(_LINE_FRAMES if moving else 1):
                clock.now = number / _FRAME_RATE
                film.strip.append(pictures.strip_on_desktop(window))

        def point_at_icon() -> None:
            film.hold(1.2, pointer=QPointF(icon))
            with _hovered(window.application_buttons[0]) as button:
                show_strip()
                film.hold(0.5)
                film.windows = [_tooltip(button, window, icon)]
                film.hold(2.3)
            film.click()
            film.windows = []

        film.corner = corner
        show_strip()
        film.hold(1.5)
        film.hold(1, view=_STRIP_VIEW)
        point_at_icon()

        window.application_buttons[0].click()
        pictures.process_events()
        show_strip()
        [dialog] = [d for d in window.findChildren(QDialog) if d.isVisible()]
        [install] = [b for b in dialog.findChildren(QPushButton) if b.isDefault()]
        size = QSize(dialog.width(), dialog.height() + pictures.TITLE_BAR_HEIGHT)
        place = pictures.DESKTOP.center() - QRect(QPoint(0, 24), size).center()
        film.windows = [_framed(dialog, place)]
        film.hold(0.8, view=_QUESTION_VIEW)
        film.hold(1.7)
        target = install.mapTo(dialog, install.rect().center())
        target += place + QPoint(0, pictures.TITLE_BAR_HEIGHT)
        film.hold(1.2, pointer=QPointF(target))
        with _hovered(install):
            film.windows = [_framed(dialog, place)]
            film.hold(0.6)
        film.click()

        install.click()
        film.windows = []
        pictures.process_events()
        show_strip(moving=True)
        film.hold(1.2, pointer=aside, view=_STRIP_VIEW)
        film.hold(1.8)
        film.caption = "The installation takes longer. The wait is shortened here."
        film.hold(2.8)
        film.caption = ""

        with patch.object(strip, "read_installed_tools", lambda: tools):
            installed.set()
            pictures.wait_until(window.refresh_action.isEnabled)
            show_strip()
            notice = window.done_notice
            offset = corner + notice.pos() - window.pos()
            film.windows = [(notice.grab(), offset)]
            film.hold(3.5)
            film.windows = []
            film.hold(0.5)
            point_at_icon()

            window.application_buttons[0].click()
            pictures.process_events()
            show_strip(moving=True)
            film.hold(1.2, pointer=aside)
            film.hold(1.2, view=_WHOLE_SCREEN)
            started.set()
            button = window.application_buttons[0]
            pictures.wait_until(lambda: button.activity is None)
            show_strip()


def _show_tool(film: _Film) -> None:
    """Show the start window of RawTrace QC as a new user sees it."""
    settings = default_data_directory() / "config.json"
    if not settings.is_relative_to(pictures.USER_DIRECTORY.name):
        raise RuntimeError(f"{_TOOL} does not use the temporary folder.")
    settings.parent.mkdir(parents=True, exist_ok=True)
    # The default folder for the reports contains the name of the user.
    settings.write_text(json.dumps({"report_directory": "C:/Reports"}), "utf-8")
    # Without an icon of its own, the window would show the one of the launcher.
    QtWidgets.QApplication.setWindowIcon(QIcon())
    QtWidgets.QApplication.setStyle("Fusion")
    window = create_window(QtCore, QtGui, QtWidgets)
    # Never shown, because Windows would limit its size to the screen of the developer.
    window.resize(1180, 812)
    window.refresh_thermo_status()
    # The tool for Thermo files is missing in the temporary folder.
    pictures.wait_until(lambda: not window.thermo_tool_attention.isHidden())
    film.windows = [_framed(window, QPoint(130, 4), resizable=True)]
    film.hold(6)
    window.close()


class _Film:
    """The desktop with the strip, windows and a pointer, written frame by frame.

    Change the attributes to change what the next frames show.

    Args:
        frames: Receives the frames as raw pixels.

    Attributes:
        corner: Place of the strip on the desktop.
        strip: Pictures of the strip that alternate. One picture stands still.
        windows: Pictures on top of the strip with their places on the desktop.
        caption: A text at the lower edge, or `''`.
        seconds: Length of the film so far.
    """

    def __init__(self, frames: IO[bytes]) -> None:
        self.corner = QPoint()
        self.strip: Sequence[QPixmap] = ()
        self.windows: list[tuple[QPixmap, QPoint]] = []
        self.caption = ""
        self._frames = frames
        self._count = 0
        self._pointer = QPointF(720, 480)
        self._view = _WHOLE_SCREEN
        self._desktop = pictures.empty_picture(*pictures.DESKTOP.size().toTuple())
        painter = QPainter(self._desktop)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pictures.draw_desktop(painter)
        painter.end()

    @property
    def seconds(self) -> float:
        return self._count / _FRAME_RATE

    def hold(
        self,
        seconds: float,
        *,
        pointer: QPointF | None = None,
        view: QRectF | None = None,
    ) -> None:
        """Show the same for some time, while the pointer or the view moves.

        Args:
            seconds: The time.
            pointer: Place to which the pointer moves. Defaults to None.
            view: Part of the desktop that fills the picture at the end. Defaults to
                None.
        """
        count = round(seconds * _FRAME_RATE)
        old_pointer, old_view = self._pointer, self._view
        still = pointer is None and view is None and len(self.strip) == 1
        frame = b""
        for number in range(1, count + 1):
            progress = (1 - math.cos(math.pi * number / count)) / 2
            if pointer is not None:
                self._pointer = old_pointer + (pointer - old_pointer) * progress
            if view is not None:
                self._view = QRectF(
                    old_view.topLeft()
                    + (view.topLeft() - old_view.topLeft()) * progress,
                    old_view.size() + (view.size() - old_view.size()) * progress,
                )
            if not still or not frame:
                frame = self._draw()
            self._write(frame)

    def click(self) -> None:
        """Show a click of the mouse as a ring around the pointer."""
        for radius in range(4, 20, 2):
            self._write(self._draw(ring=radius))

    def _write(self, frame: bytes) -> None:
        self._frames.write(frame)
        self._count += 1

    def _draw(self, ring: int = 0) -> bytes:
        image = QImage(_SIZE, QImage.Format.Format_RGB32)
        painter = QPainter(image)
        painter.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        scale = _SIZE.width() / self._view.width()
        painter.scale(scale, scale)
        painter.translate(-self._view.topLeft())
        painter.drawPixmap(0, 0, self._desktop)
        painter.drawPixmap(self.corner, self.strip[self._count % len(self.strip)])
        for picture, position in self.windows:
            painter.drawPixmap(position, picture)
        if ring:
            painter.setPen(QPen(QColor(4, 56, 85, 200 - 8 * ring), 2.5))
            painter.drawEllipse(self._pointer, ring, ring)
        painter.translate(self._pointer)
        painter.setPen(QPen(QColor("black"), 1))
        painter.setBrush(QColor("white"))
        painter.drawPolygon(_POINTER)
        painter.resetTransform()
        if self.caption:
            self._draw_caption(painter)
        painter.end()
        return image.constBits().tobytes()

    def _draw_caption(self, painter: QPainter) -> None:
        painter.setFont(pictures.font(40, QFont.Weight.DemiBold))
        width = painter.fontMetrics().horizontalAdvance(self.caption) + 90
        box = QRect((_SIZE.width() - width) // 2, _SIZE.height() - 500, width, 100)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#043855"))
        painter.drawRoundedRect(box, 16, 16)
        painter.setPen(QColor("white"))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, self.caption)


_POINTER = [
    QPointF(x, y)
    for x, y in (
        (0, 0),
        (0, 17),
        (4, 13.2),
        (6.6, 19),
        (9.2, 17.9),
        (6.7, 12.2),
        (12, 12),
    )
]


@contextmanager
def _encode(encoder: str, output: Path) -> Iterator[IO[bytes]]:
    """Write the frames that the block creates to the three files."""
    command = [
        *(encoder, "-y", "-loglevel", "error"),
        *("-f", "rawvideo", "-pix_fmt", "bgra"),
        *("-s", f"{_SIZE.width()}x{_SIZE.height()}", "-r", str(_FRAME_RATE)),
        *("-i", "-", "-filter_complex", _ENCODING),
        *("-map", "[mp4]", "-c:v", "libx264", "-crf", "20", "-preset", "medium"),
        *("-movflags", "+faststart", f"{output}.mp4"),
        *("-map", "[png]", "-frames:v", "1", "-update", "1", f"{output}.png"),
        *("-map", "[gif]", f"{output}.gif"),
    ]
    with Popen(command, stdin=PIPE) as process:
        assert process.stdin is not None
        yield process.stdin
    if process.returncode:
        raise RuntimeError(f"ffmpeg stopped with exit code {process.returncode}.")


@contextmanager
def _hovered[T: QWidget](widget: T) -> Iterator[T]:
    """Show a widget as if the pointer were on it."""
    for inside in (True, False):
        widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, inside)
        widget.update()
        # The look of a button changes gradually.
        for _ in range(6):
            pictures.process_events()
        if inside:
            yield widget


def _tooltip(
    button: QWidget, window: StripWindow, pointer: QPoint
) -> tuple[QPixmap, QPoint]:
    """Return the real tooltip of a button and its place on the desktop."""
    QToolTip.showText(window.pos(), button.toolTip(), button)
    pictures.process_events()
    [label] = [
        widget
        for widget in QtWidgets.QApplication.topLevelWidgets()
        if isinstance(widget, QLabel) and widget.text() == button.toolTip()
    ]
    # Qt shows a tooltip at this distance from the pointer.
    shown = label.grab(), pointer + QPoint(2, 21)
    QToolTip.hideText()
    return shown


def _framed(
    widget: QWidget, position: QPoint, *, resizable: bool = False
) -> tuple[QPixmap, QPoint]:
    """Draw a window with its title bar and shadow, for a place on the desktop."""
    margin = 14
    picture = pictures.empty_picture(
        widget.width() + 2 * margin,
        widget.height() + pictures.TITLE_BAR_HEIGHT + 2 * margin,
    )
    painter = QPainter(picture)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pictures.draw_window(painter, widget, QPoint(margin, margin), resizable=resizable)
    painter.end()
    return picture, position - QPoint(margin, margin)


if __name__ == "__main__":
    sys.exit(main())
