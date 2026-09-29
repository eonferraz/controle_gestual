from __future__ import annotations

import os
import sys
import time


class NativeLogSilencer:
    """Oculta temporariamente diagnósticos conhecidos emitidos pelo MediaPipe.

    O MediaPipe/TFLite grava alguns avisos internos diretamente no stderr antes
    de configurar o próprio logger. Eles não representam falha de câmera ou de
    rastreamento. A supressão dura apenas durante a inicialização; erros reais
    posteriores continuam visíveis no console.
    """

    def __init__(self, seconds: float = 5.0) -> None:
        self._seconds = max(0.0, float(seconds))
        self._until = 0.0
        self._stderr_fd: int | None = None
        self._saved_fd: int | None = None
        self._null_fd: int | None = None

    @property
    def active(self) -> bool:
        return self._saved_fd is not None

    def start(self) -> None:
        if self._seconds <= 0.0:
            return
        if self.active:
            # Uma segunda inicialização nativa (por exemplo, ao trocar de Mãos
            # para Cabeça) prolonga a janela para cobrir logs assíncronos.
            self._until = max(self._until, time.monotonic() + self._seconds)
            return
        try:
            stderr_fd = sys.stderr.fileno()
            saved_fd = os.dup(stderr_fd)
            null_fd = os.open(os.devnull, os.O_WRONLY)
            os.dup2(null_fd, stderr_fd)
        except (AttributeError, OSError):
            return
        self._stderr_fd = stderr_fd
        self._saved_fd = saved_fd
        self._null_fd = null_fd
        self._until = time.monotonic() + self._seconds

    def update(self, now: float | None = None) -> None:
        if self.active and (time.monotonic() if now is None else now) >= self._until:
            self.stop()

    def stop(self) -> None:
        if not self.active:
            return
        try:
            assert self._stderr_fd is not None and self._saved_fd is not None
            os.dup2(self._saved_fd, self._stderr_fd)
        finally:
            if self._saved_fd is not None:
                os.close(self._saved_fd)
            if self._null_fd is not None:
                os.close(self._null_fd)
            self._stderr_fd = None
            self._saved_fd = None
            self._null_fd = None
