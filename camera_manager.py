from __future__ import annotations

import threading
import time
from typing import Any

import cv2


class DynamicCameraManager:
    """Mantém uma única câmera ativa e procura dispositivos em uma thread separada.

    O capture ativo é usado apenas pelo thread de tracking. A enumeração de novas
    câmeras acontece em background para que abrir/probar índices DirectShow não
    interrompa o MediaPipe nem derrube o FPS do controle.
    """

    def __init__(self, settings: dict, cv2_api=cv2) -> None:
        self.cv2 = cv2_api
        self.settings = dict(settings)
        self.capture: Any | None = None
        self.active_index: int | None = None
        self.failures = 0

        self._available: list[int] = []
        self._available_lock = threading.RLock()
        self._settings_lock = threading.RLock()
        self._scan_now = threading.Event()
        self._full_scan_now = threading.Event()
        self._stop = threading.Event()
        self._scan_thread = threading.Thread(target=self._scan_loop, name="CameraScanner", daemon=True)

        # A câmera configurada é o caminho comum. Abri-la antes de iniciar a
        # enumeração evita esperar a sondagem de todos os índices inexistentes.
        preferred = self._preferred_index()
        if preferred is not None:
            try:
                self.select(preferred)
            except Exception:
                # O scanner em background ainda tentará encontrar outra câmera.
                pass
        self._scan_thread.start()

    @property
    def available(self) -> list[int]:
        with self._available_lock:
            return list(self._available)

    def update_settings(self, settings: dict) -> None:
        with self._settings_lock:
            self.settings = dict(settings)
        # Recarregar limiares/gestos não deve disparar uma enumeração completa
        # dos dispositivos. Se não há câmera, apenas acordamos o scanner leve.
        if self.active_index is None:
            self._scan_now.set()

    def _settings_snapshot(self) -> dict:
        with self._settings_lock:
            return dict(self.settings)

    def _preferred_index(self) -> int | None:
        preferred = self._settings_snapshot().get("preferred_index")
        try:
            return int(preferred) if preferred is not None else None
        except (TypeError, ValueError):
            return None

    def _open(self, index: int, configure: bool = True):
        settings = self._settings_snapshot()
        # DirectShow costuma ter a menor latencia, mas nao abre todas as cameras
        # modernas/virtuais do Windows. Tente os backends disponiveis antes de
        # declarar o dispositivo ausente.
        backends: list[int] = []
        for name in ("CAP_DSHOW", "CAP_MSMF", "CAP_ANY"):
            backend = getattr(self.cv2, name, None)
            if backend is not None and backend not in backends:
                backends.append(backend)
        if not backends:
            backends.append(0)

        cap = None
        for backend in backends:
            candidate = self.cv2.VideoCapture(index, backend)
            if candidate.isOpened():
                cap = candidate
                break
            candidate.release()
        if cap is None:
            return None
        if configure:
            cap.set(self.cv2.CAP_PROP_FRAME_WIDTH, int(settings.get("width", 640)))
            cap.set(self.cv2.CAP_PROP_FRAME_HEIGHT, int(settings.get("height", 360)))
            if hasattr(self.cv2, "CAP_PROP_BUFFERSIZE"):
                cap.set(self.cv2.CAP_PROP_BUFFERSIZE, 1)
        return cap

    def _probe(self, index: int) -> bool:
        """Probe leve: abre o dispositivo, sem configurar resolução nem ler frame."""
        probe = self._open(index, configure=False)
        if probe is None:
            return False
        try:
            return True
        finally:
            probe.release()

    def _perform_scan(self, full: bool = True) -> None:
        settings = self._settings_snapshot()
        limit = min(32, max(1, int(settings.get("scan_limit", 12))))
        found: list[int] = []
        preferred = self._preferred_index()
        indexes = list(range(limit))
        if preferred is not None and 0 <= preferred < limit:
            indexes.remove(preferred)
            indexes.insert(0, preferred)

        for index in indexes:
            if self._stop.is_set():
                return
            # Nunca tentamos reabrir a câmera que está fornecendo frames ao tracking.
            if index == self.active_index:
                found.append(index)
                if not full:
                    return
                continue
            if self._probe(index):
                found.append(index)
                self._add_available(index)
                # Na descoberta automática basta achar uma câmera utilizável. A
                # lista completa continua disponível pelo botão "Atualizar".
                if not full:
                    return
        if full:
            with self._available_lock:
                self._available = sorted(set(found))

    def _scan_loop(self) -> None:
        # Sem câmera, procura apenas até encontrar a primeira. Com câmera ativa,
        # não abre backends periodicamente: isso pode bloquear o driver que está
        # entregando os frames. Uma busca completa ocorre apenas sob solicitação.
        while not self._stop.is_set():
            settings = self._settings_snapshot()
            full_scan = self._full_scan_now.is_set()
            self._full_scan_now.clear()
            scan_while_active = bool(settings.get("scan_while_active", False))
            if full_scan or self.active_index is None or scan_while_active:
                try:
                    self._perform_scan(full=full_scan)
                except Exception:
                    # Descoberta de dispositivos nunca deve derrubar o runtime.
                    pass
            interval = max(1.0, float(settings.get("scan_interval_seconds", 5.0)))
            self._scan_now.wait(timeout=interval)
            self._scan_now.clear()

    def refresh(self, force: bool = False) -> list[int]:
        """Agenda uma nova enumeração sem bloquear o thread chamador."""
        if force:
            self._full_scan_now.set()
            self._scan_now.set()
        return self.available

    def _add_available(self, index: int) -> None:
        with self._available_lock:
            if index not in self._available:
                self._available.append(index)
                self._available.sort()

    def _remove_available(self, index: int | None) -> None:
        if index is None:
            return
        with self._available_lock:
            self._available = [i for i in self._available if i != index]

    def select(self, index: int | None) -> bool:
        if index == self.active_index and self.capture is not None and self.capture.isOpened():
            return True
        self.release_active()
        if index is None:
            return False
        cap = self._open(int(index), configure=True)
        if cap is None:
            self._remove_available(int(index))
            self.refresh(force=True)
            return False
        self.capture = cap
        self.active_index = int(index)
        self.failures = 0
        self._add_available(self.active_index)
        return True

    def _best_available(self) -> int | None:
        choices = self.available
        if not choices:
            return None
        preferred = self._preferred_index()
        if preferred in choices:
            return preferred
        return choices[0]

    def read(self):
        if self.capture is None:
            choice = self._best_available()
            if choice is not None:
                self.select(choice)
            else:
                self.refresh(force=False)
            if self.capture is None:
                return None

        ok, frame = self.capture.read()
        if ok and frame is not None:
            self.failures = 0
            return frame

        self.failures += 1
        if self.failures >= 4:
            lost = self.active_index
            self.release_active()
            self._remove_available(lost)
            self.refresh(force=True)
            # Pode existir outra câmera já conhecida; troca sem aguardar o scan.
            choice = self._best_available()
            if choice is not None and choice != lost:
                self.select(choice)
        return None

    def release_active(self) -> None:
        if self.capture is not None:
            try:
                self.capture.release()
            except Exception:
                pass
        self.capture = None
        self.active_index = None
        self.failures = 0

    def close(self) -> None:
        self._stop.set()
        self._scan_now.set()
        if self._scan_thread.is_alive():
            self._scan_thread.join(timeout=1.5)
        self.release_active()
