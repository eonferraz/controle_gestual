from config_manager import DEFAULT_CONFIG
from gesture_calibration import calculate_gesture_calibration


def _samples(value_map, n=12):
    return [{**value_map} for _ in range(n)]


def test_calibration_derives_personal_thresholds():
    samples = {
        "open": _samples({"tip": 2.5, "idx": 1.15, "mid": 1.10, "vgap": 0.45, "two": None}),
        "fist": _samples({"tip": 1.25, "idx": 0.9, "mid": 0.9, "vgap": 0.3, "two": None}),
        "v": _samples({"tip": 2.0, "idx": 1.0, "mid": 1.0, "vgap": 0.90, "two": None}),
        "index": _samples({"tip": 2.0, "idx": 0.32, "mid": 0.9, "vgap": 0.4, "two": None}),
        "middle": _samples({"tip": 2.0, "idx": 0.9, "mid": 0.34, "vgap": 0.4, "two": None}),
        "together": _samples({"tip": 2.0, "idx": 1.0, "mid": 1.0, "vgap": 0.4, "two": 1.20}),
    }
    cfg, summary = calculate_gesture_calibration(samples, DEFAULT_CONFIG)
    assert cfg["tracking"]["shape_calibrated"] is True
    assert 0.3 <= summary["index_pinch_threshold"] <= 0.75
    assert summary["fist_tip_distance_max_ratio"] < summary["open_tip_distance_min_ratio"]
    assert summary["together_distance_ratio"] > 1.20


def test_calibration_rejects_ambiguous_open_and_fist():
    samples = {
        "open": _samples({"tip": 1.3, "idx": 1.1, "mid": 1.1, "vgap": 0.5, "two": None}),
        "fist": _samples({"tip": 1.29, "idx": 0.9, "mid": 0.9, "vgap": 0.3, "two": None}),
        "v": _samples({"tip": 2.0, "idx": 1.0, "mid": 1.0, "vgap": 0.9, "two": None}),
        "index": _samples({"tip": 2.0, "idx": 0.3, "mid": 0.9, "vgap": 0.4, "two": None}),
        "middle": _samples({"tip": 2.0, "idx": 0.9, "mid": 0.3, "vgap": 0.4, "two": None}),
        "together": _samples({"tip": 2.0, "idx": 1.0, "mid": 1.0, "vgap": 0.4, "two": 1.2}),
    }
    try:
        calculate_gesture_calibration(samples, DEFAULT_CONFIG)
    except ValueError:
        pass
    else:
        raise AssertionError("calibração ambígua deveria falhar")
