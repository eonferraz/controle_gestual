from dataclasses import dataclass
from calibration import HandCalibration


@dataclass
class Screen:
    left: int = 0
    top: int = 0
    width: int = 1920
    height: int = 1080


def test_default_calibration_maps_center_to_screen_center():
    c = HandCalibration()
    x, y = c.map_to_screen((0.5, 0.5), Screen(), 100)
    assert 950 < x < 970
    assert 530 < y < 550
