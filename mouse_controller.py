from __future__ import annotations

import ctypes
import math
import sys
from dataclasses import dataclass

import pyautogui


@dataclass(frozen=True)
class ScreenBounds:
    left: int
    top: int
    width: int
    height: int


@dataclass(frozen=True)
class MoveDiagnostics:
    dynamic_deadzone: float = 0.0
    speed_limit: float = 0.0
    target_distance: float = 0.0


class MouseController:
    def __init__(self) -> None:
        self._enable_dpi_awareness()
        pyautogui.PAUSE = 0.0
        pyautogui.FAILSAFE = False
        self.left_pressed = False
        self._last_move_at: float | None = None

    @staticmethod
    def _enable_dpi_awareness() -> None:
        if sys.platform != "win32":
            return
        try:
            user32 = ctypes.windll.user32
            try:
                user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
            except Exception:
                user32.SetProcessDPIAware()
        except Exception:
            pass

    def screen_size(self) -> ScreenBounds:
        if sys.platform == "win32":
            try:
                u = ctypes.windll.user32
                left = int(u.GetSystemMetrics(76))
                top = int(u.GetSystemMetrics(77))
                width = int(u.GetSystemMetrics(78))
                height = int(u.GetSystemMetrics(79))
                if width > 0 and height > 0:
                    return ScreenBounds(left, top, width, height)
            except Exception:
                pass
        size = pyautogui.size()
        return ScreenBounds(0, 0, int(size.width), int(size.height))

    def position(self) -> tuple[float, float]:
        p = pyautogui.position()
        return float(p.x), float(p.y)

    def move_adaptive(
        self,
        target_x: float,
        target_y: float,
        now: float,
        *,
        hand_speed: float,
        max_speed: float,
        min_speed: float,
        deadzone: float,
        stationary_deadzone_multiplier: float,
        hand_speed_for_max: float,
        acceleration_curve: float,
        adaptive_enabled: bool = True,
    ) -> MoveDiagnostics:
        x, y = self.position()
        dx, dy = target_x - x, target_y - y
        distance = math.hypot(dx, dy)

        max_speed = max(100.0, float(max_speed))
        min_speed = min(max_speed, max(50.0, float(min_speed)))
        base_deadzone = max(0.0, float(deadzone))

        if adaptive_enabled:
            ref = max(0.05, float(hand_speed_for_max))
            normalized = min(1.0, max(0.0, float(hand_speed) / ref))
            curve = max(0.25, float(acceleration_curve))
            response = normalized ** curve
            speed_limit = min_speed + (max_speed - min_speed) * response
            stillness = 1.0 - normalized
            multiplier = 1.0 + stillness * max(0.0, float(stationary_deadzone_multiplier) - 1.0)
            dynamic_deadzone = base_deadzone * multiplier
        else:
            speed_limit = max_speed
            dynamic_deadzone = base_deadzone

        if distance <= dynamic_deadzone:
            self._last_move_at = now
            return MoveDiagnostics(dynamic_deadzone, speed_limit, distance)

        if self._last_move_at is None:
            dt = 1 / 60
        else:
            dt = min(0.05, max(1 / 240, now - self._last_move_at))
        self._last_move_at = now

        max_step = speed_limit * dt
        if distance > max_step:
            scale = max_step / distance
            dx *= scale
            dy *= scale
        pyautogui.moveTo(int(x + dx), int(y + dy), _pause=False)
        return MoveDiagnostics(dynamic_deadzone, speed_limit, distance)

    def move_limited(self, target_x: float, target_y: float, now: float, max_speed: float, deadzone: float) -> None:
        self.move_adaptive(
            target_x,
            target_y,
            now,
            hand_speed=1.0,
            max_speed=max_speed,
            min_speed=max_speed,
            deadzone=deadzone,
            stationary_deadzone_multiplier=1.0,
            hand_speed_for_max=1.0,
            acceleration_curve=1.0,
            adaptive_enabled=False,
        )

    def left_click(self) -> None:
        if not self.left_pressed:
            pyautogui.click(button="left", _pause=False)

    def double_click(self) -> None:
        if not self.left_pressed:
            pyautogui.doubleClick(button="left", interval=0.08, _pause=False)

    def right_click(self) -> None:
        if not self.left_pressed:
            pyautogui.click(button="right", _pause=False)

    def left_down(self) -> None:
        if not self.left_pressed:
            self.left_pressed = True
            pyautogui.mouseDown(button="left", _pause=False)

    def left_up(self) -> None:
        if self.left_pressed:
            try:
                pyautogui.mouseUp(button="left", _pause=False)
            finally:
                self.left_pressed = False

    def scroll(self, steps: int) -> None:
        if steps:
            pyautogui.scroll(int(steps), _pause=False)

    def zoom(self, steps: int) -> None:
        if steps:
            pyautogui.keyDown("ctrl", _pause=False)
            try:
                pyautogui.scroll(int(steps), _pause=False)
            finally:
                pyautogui.keyUp("ctrl", _pause=False)

    def hotkey(self, *keys: str) -> None:
        pyautogui.hotkey(*keys, _pause=False)

    def center_cursor(self) -> None:
        s = self.screen_size()
        pyautogui.moveTo(s.left + s.width // 2, s.top + s.height // 2, _pause=False)

    def release_all(self) -> None:
        try:
            self.left_up()
        except Exception:
            self.left_pressed = False
