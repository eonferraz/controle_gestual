from temporal import GestureStabilizer


def test_state_machine_phases():
    s = GestureStabilizer(confirmation_seconds=0.05, release_seconds=0.05, hold_seconds=0.20)
    s.update("INDEX_PINCH", 0.00)
    assert s.diagnostic(0.02)["phase"] == "CANDIDATE"
    s.update("INDEX_PINCH", 0.06)
    assert s.diagnostic(0.06)["phase"] == "CONFIRMED"
    assert s.diagnostic(0.30)["phase"] == "HOLDING"
    s.update("NEUTRAL", 0.31)
    assert s.diagnostic(0.32)["phase"] == "RELEASING"
    s.update("NEUTRAL", 0.37)
    assert s.diagnostic(0.37)["phase"] == "IDLE"
