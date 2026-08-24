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
