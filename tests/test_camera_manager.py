import time

from camera_manager import DynamicCameraManager


class FakeCapture:
    def __init__(self, index):
        self.index = index
        self.released = False

    def isOpened(self):
        return self.index in {0, 2}

    def release(self):
        self.released = True

    def set(self, *_args):
        return True

    def read(self):
        return False, None


class FakeCV2:
    CAP_DSHOW = 700
    CAP_PROP_FRAME_WIDTH = 3
    CAP_PROP_FRAME_HEIGHT = 4
    CAP_PROP_BUFFERSIZE = 38

    def VideoCapture(self, index, _backend):
        # Simula o custo real de abrir/probar uma câmera no Windows.
        time.sleep(0.03)
        return FakeCapture(index)


def test_refresh_only_schedules_scan_and_does_not_block():
    manager = DynamicCameraManager(
        {"scan_limit": 4, "scan_interval_seconds": 60, "width": 640, "height": 360},
        cv2_api=FakeCV2(),
    )
    try:
        started = time.perf_counter()
        manager.refresh(force=True)
        elapsed = time.perf_counter() - started
        assert elapsed < 0.02
    finally:
        manager.close()


class FallbackCV2(FakeCV2):
    CAP_MSMF = 1400
    CAP_ANY = 0

    def __init__(self):
        self.attempts = []

    def VideoCapture(self, index, backend):
        self.attempts.append((index, backend))
        capture = FakeCapture(index)
        capture.isOpened = lambda: backend == self.CAP_MSMF
        return capture


def test_open_falls_back_to_media_foundation():
    api = FallbackCV2()
    manager = DynamicCameraManager(
        {"scan_limit": 1, "scan_interval_seconds": 60, "width": 640, "height": 360},
        cv2_api=api,
    )
    try:
        assert manager.select(0)
        assert manager.active_index == 0
        assert (0, api.CAP_DSHOW) in api.attempts
        assert (0, api.CAP_MSMF) in api.attempts
    finally:
        manager.close()


class CountingCV2(FakeCV2):
    def __init__(self):
        self.attempts = []

    def VideoCapture(self, index, backend):
        self.attempts.append((index, backend))
        return FakeCapture(index)


def test_preferred_camera_opens_without_scanning_missing_indexes():
    api = CountingCV2()
    manager = DynamicCameraManager(
        {
            "preferred_index": 0,
            "scan_limit": 12,
            "scan_interval_seconds": 60,
            "scan_while_active": False,
            "width": 640,
            "height": 360,
        },
        cv2_api=api,
    )
    try:
        # Mesmo ao acordar pelo intervalo, uma câmera ativa não deve provocar
        # nova sondagem de backends (somente refresh(force=True) faz isso).
        manager._scan_now.set()
        time.sleep(0.02)
        assert manager.active_index == 0
        assert {index for index, _backend in api.attempts} == {0}
    finally:
        manager.close()


class ExplodingPropertyCapture(FakeCapture):
    def set(self, prop, _value):
        if prop == FakeCV2.CAP_PROP_FRAME_HEIGHT:
            raise RuntimeError("Unknown C++ exception")
        return True


class ExplodingPropertyCV2(FakeCV2):
    def VideoCapture(self, index, _backend):
        return ExplodingPropertyCapture(index)


def test_unsupported_camera_property_does_not_abort_selection():
    manager = DynamicCameraManager(
        {"preferred_index": 0, "scan_limit": 1, "scan_interval_seconds": 60, "width": 640, "height": 360},
        cv2_api=ExplodingPropertyCV2(),
    )
    try:
        assert manager.active_index == 0
        assert manager.capture is not None
    finally:
        manager.close()


class ExplodingReadCapture(FakeCapture):
    def read(self):
        raise RuntimeError("driver read failure")


class ExplodingReadCV2(FakeCV2):
    def VideoCapture(self, index, _backend):
        return ExplodingReadCapture(index)


def test_camera_read_exception_is_treated_as_a_lost_frame():
    manager = DynamicCameraManager(
        {"preferred_index": 0, "scan_limit": 1, "scan_interval_seconds": 60, "width": 640, "height": 360},
        cv2_api=ExplodingReadCV2(),
    )
    try:
        assert manager.read() is None
        assert manager.failures == 1
    finally:
        manager.close()


class NoCameraCapture(FakeCapture):
    def isOpened(self):
        return False


class CountingNoCameraCV2(FakeCV2):
    def __init__(self):
        self.open_count = 0

    def VideoCapture(self, index, _backend):
        self.open_count += 1
        return NoCameraCapture(index)


def test_missing_camera_does_not_trigger_a_scan_per_read():
    api = CountingNoCameraCV2()
    manager = DynamicCameraManager(
        {"scan_limit": 3, "scan_interval_seconds": 5, "width": 640, "height": 360},
        cv2_api=api,
    )
    try:
        time.sleep(0.05)
        initial_opens = api.open_count
        for _ in range(50):
            assert manager.read() is None
        time.sleep(0.05)
        # No máximo uma varredura que já estivesse pendente; nunca 50 novas.
        assert api.open_count <= initial_opens + 3
    finally:
        manager.close()


class WarmupCapture(FakeCapture):
    def __init__(self, index):
        super().__init__(index)
        self.read_count = 0

    def read(self):
        self.read_count += 1
        if self.read_count <= 8:
            return False, None
        return True, object()


class WarmupCV2(FakeCV2):
    def __init__(self):
        self.open_count = 0

    def VideoCapture(self, index, _backend):
        self.open_count += 1
        return WarmupCapture(index)


def test_camera_is_not_reopened_during_startup_warmup():
    api = WarmupCV2()
    manager = DynamicCameraManager(
        {
            "preferred_index": 0,
            "scan_limit": 1,
            "scan_interval_seconds": 60,
            "startup_grace_seconds": 1.5,
            "read_failure_limit": 4,
            "width": 640,
            "height": 360,
        },
        cv2_api=api,
    )
    try:
        for _ in range(8):
            assert manager.read() is None
        assert manager.read() is not None
        assert manager.active_index == 0
        assert api.open_count == 1
    finally:
        manager.close()
