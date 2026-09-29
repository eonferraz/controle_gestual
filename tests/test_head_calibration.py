from config_manager import DEFAULT_CONFIG
from head_calibration import calculate_head_calibration


def _samples(inverted_horizontal=False, inverted_vertical=False):
    hs = -1 if inverted_horizontal else 1
    vs = -1 if inverted_vertical else 1
    return {
        "center": [(2.0, -1.0), (2.2, -0.9), (1.9, -1.1), (2.1, -1.0)],
        "right": [(2.0 + hs * 20.0, -1.0)] * 4,
        "left": [(2.0 - hs * 18.0, -1.0)] * 4,
        "up": [(2.0, -1.0 - vs * 13.0)] * 4,
        "down": [(2.0, -1.0 + vs * 16.0)] * 4,
    }


def test_head_calibration_detects_normal_axes():
    config, summary = calculate_head_calibration(_samples(), DEFAULT_CONFIG)
    assert config["head"]["invert_horizontal"] is False
    assert config["head"]["invert_vertical"] is False
    assert 8.0 <= summary["yaw_full_speed_degrees"] <= 40.0
    assert 8.0 <= summary["pitch_full_speed_degrees"] <= 35.0


def test_head_calibration_detects_inverted_axes():
    config, _summary = calculate_head_calibration(_samples(True, True), DEFAULT_CONFIG)
    assert config["head"]["invert_horizontal"] is True
    assert config["head"]["invert_vertical"] is True


def test_head_calibration_rejects_indistinct_directions():
    samples = _samples()
    samples["left"] = samples["right"]
    try:
        calculate_head_calibration(samples, DEFAULT_CONFIG)
    except ValueError as exc:
        assert "direita/esquerda" in str(exc)
    else:
        raise AssertionError("Calibração ambígua deveria ser rejeitada")
