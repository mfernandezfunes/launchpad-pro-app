from __future__ import annotations

from typing import Callable, Optional

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from engine.startup_animation import END_PAUSE_MS, FRAME_MS, frame_updates, frames


class StartupAnimation(QObject):
    """Reproduce la animación de bienvenida en el Launchpad con un QTimer
    (en el hilo de la UI, sin bloquearla). Emite finished al terminar o al
    cortarla con stop()."""

    finished = pyqtSignal()

    def __init__(self, send: Callable[[int, int], None], parent=None) -> None:
        super().__init__(parent)
        self._send = send
        self._updates = frame_updates(frames())
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._next)

    @property
    def running(self) -> bool:
        return self._timer.isActive() or 0 < self._step < len(self._updates)

    def start(self) -> None:
        self._step = 0
        self._next()

    def stop(self) -> None:
        """Corta la animación (p. ej. si se toca un pad)."""
        if self.running:
            self._timer.stop()
            self._step = len(self._updates)
            self.finished.emit()

    def _next(self) -> None:
        if self._step >= len(self._updates):
            self.finished.emit()
            return
        for pad_id, color in self._updates[self._step].items():
            self._send(pad_id, color)
        self._step += 1
        last = self._step == len(self._updates)
        self._timer.start(END_PAUSE_MS if last else FRAME_MS)
