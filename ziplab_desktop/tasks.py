"""Run slow library calls off the interface thread."""

from __future__ import annotations

import threading
import traceback
from typing import Any, Callable, Optional

from PySide6.QtCore import QObject, Signal, Slot


class Task(QObject):
    """Runs `func(task)` in a background thread and reports back through signals.

    The worker only emits `_event`. It is delivered to `_dispatch`, a slot of this object,
    which lives in the interface thread, so every public signal is emitted there and its
    handlers may touch widgets. The thread is a daemon: closing the window never hangs.
    """

    succeeded = Signal(object)
    failed = Signal(str)
    progress = Signal(str)
    partial = Signal(object)
    _event = Signal(str, object)

    def __init__(self, func: Callable[["Task"], Any], parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self._func = func
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._event.connect(self._dispatch)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def stopped(self) -> bool:
        return self._stop.is_set()

    # Called from the worker thread
    def report_progress(self, text: str) -> None:
        self._event.emit("progress", text)

    def report_partial(self, value: Any) -> None:
        self._event.emit("partial", value)

    def _run(self) -> None:
        try:
            result = self._func(self)
        except (ValueError, OSError) as exc:
            self._event.emit("failed", str(exc))
        except MemoryError:
            self._event.emit("failed", "Không đủ bộ nhớ để xử lý tệp này.")
        except Exception as exc:  # unexpected: show it, and keep the details for debugging
            traceback.print_exc()
            self._event.emit("failed", f"Lỗi không mong đợi: {type(exc).__name__}: {exc}")
        else:
            self._event.emit("succeeded", result)

    @Slot(str, object)
    def _dispatch(self, kind: str, value: Any) -> None:
        getattr(self, kind).emit(value)
