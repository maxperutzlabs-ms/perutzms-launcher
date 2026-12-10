"""Running core calls off the UI thread."""

from __future__ import annotations

from collections.abc import Callable

import shiboken6
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


def run_in_background[T](
    parent: QObject,
    function: Callable[[], T],
    on_success: Callable[[T], None],
    on_failure: Callable[[Exception], None],
) -> None:
    """Run a function in Qt's global thread pool and report its outcome.

    The callbacks run in the UI thread, after the function has returned or
    raised. If the parent is deleted first, for example because the user quit,
    the outcome is dropped.

    Args:
        parent: Object in the UI thread that owns the task until it has finished.
        function: The function to run, without arguments.
        on_success: Called with the result of the function.
        on_failure: Called with the exception that the function raised.
    """
    signals = _Signals(parent)
    signals.succeeded.connect(on_success)
    signals.failed.connect(on_failure)
    signals.succeeded.connect(signals.deleteLater)
    signals.failed.connect(signals.deleteLater)
    QThreadPool.globalInstance().start(_Task(function, signals))


class _Signals(QObject):
    succeeded = Signal(object)
    failed = Signal(object)


class _Task(QRunnable):
    def __init__(self, function: Callable[[], object], signals: _Signals) -> None:
        super().__init__()
        self._function = function
        self._signals = signals

    def run(self) -> None:
        try:
            result = self._function()
        except Exception as error:
            succeeded, outcome = False, error
        else:
            succeeded, outcome = True, result
        if shiboken6.isValid(self._signals):
            signals = self._signals
            (signals.succeeded if succeeded else signals.failed).emit(outcome)
