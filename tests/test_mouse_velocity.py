import time
from types import SimpleNamespace

import mouse_controller as module


def test_velocity_worker_accumulates_subpixel_motion_smoothly():
    position = [100, 100]
    moves = []
    original_position = module.pyautogui.position
    original_move_to = module.pyautogui.moveTo

    def fake_position():
        return SimpleNamespace(x=position[0], y=position[1])

    def fake_move_to(x, y, **_kwargs):
        position[:] = [x, y]
        moves.append((x, y))

    module.pyautogui.position = fake_position
    module.pyautogui.moveTo = fake_move_to
    controller = module.MouseController()
    try:
        # Cada tick representa menos de um pixel; sem acumular a fração o
        # cursor permaneceria parado para sempre.
        controller.set_velocity(20.0, 0.0, smoothing_seconds=0.0)
        time.sleep(0.14)
        controller.stop_velocity()
        assert position[0] >= 102
        assert all(y == 100 for _x, y in moves)
    finally:
        controller.close()
        module.pyautogui.position = original_position
        module.pyautogui.moveTo = original_move_to
