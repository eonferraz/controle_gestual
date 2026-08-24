from temporal import GestureStabilizer, OneEuroFilter


def test_gesture_requires_confirmation():
    s = GestureStabilizer(0.1, 0.1)
    assert s.update("FIST", 0.00)[0] == "NEUTRAL"
    assert s.update("FIST", 0.05)[0] == "NEUTRAL"
    assert s.update("FIST", 0.11)[0] == "FIST"


def test_one_euro_converges():
    f = OneEuroFilter(0.85, 0.7, 1.0)
    values = [f.filter(0.5, i / 60) for i in range(10)]
    assert abs(values[-1] - 0.5) < 1e-6
