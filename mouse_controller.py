from __future__ import annotations

import ctypes
import math
import sys
import threading
import time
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
        self._last_velocity_move_at: float | None = None
        self._velocity_lock = threading.RLock()
        self._velocity_target = (0.0, 0.0)
        self._velocity_current = (0.0, 0.0)
        self._velocity_updated_at = 0.0
        self._velocity_smoothing_seconds = 0.08
        self._velocity_virtual_position: tuple[float, float] | None = None
        self._velocity_stop = threading.Event()
        self._velocity_thread = threading.Thread(target=self._velocity_loop, name="HeadCursorMover", daemon=True)
        self._velocity_thread.start()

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

    def move_velocity(self, velocity_x: float, velocity_y: float, now: float) -> None:
        """Integra velocidade preservando frações de pixel entre atualizações."""
        if abs(velocity_x) < 0.01 and abs(velocity_y) < 0.01:
            return
        with self._velocity_lock:
            if self._last_velocity_move_at is None:
                dt = 1 / 120
            else:
                dt = min(0.03, max(1 / 300, now - self._last_velocity_move_at))
            self._last_velocity_move_at = now
            actual_x, actual_y = self.position()
            if self._velocity_virtual_position is None:
                virtual_x, virtual_y = actual_x, actual_y
            else:
                virtual_x, virtual_y = self._velocity_virtual_position
                # Se outro dispositivo moveu o mouse, retomamos da posição real.
                if abs(actual_x - round(virtual_x)) > 3 or abs(actual_y - round(virtual_y)) > 3:
                    virtual_x, virtual_y = actual_x, actual_y
            screen = self.screen_size()
            virtual_x = min(screen.left + screen.width - 1, max(screen.left, virtual_x + velocity_x * dt))
            virtual_y = min(screen.top + screen.height - 1, max(screen.top, virtual_y + velocity_y * dt))
            self._velocity_virtual_position = (virtual_x, virtual_y)
            target_x, target_y = int(round(virtual_x)), int(round(virtual_y))
        if target_x != int(actual_x) or target_y != int(actual_y):
            pyautogui.moveTo(target_x, target_y, _pause=False)

    def set_velocity(self, velocity_x: float, velocity_y: float, *, smoothing_seconds: float = 0.08) -> None:
        """Atualiza o alvo; uma thread leve interpola o cursor a 120 Hz."""
        with self._velocity_lock:
            self._velocity_target = (float(velocity_x), float(velocity_y))
            self._velocity_smoothing_seconds = max(0.0, min(0.35, float(smoothing_seconds)))
            self._velocity_updated_at = time.monotonic()

    def _velocity_loop(self) -> None:
        last = time.monotonic()
        while not self._velocity_stop.wait(1 / 120):
            now = time.monotonic()
            dt = min(0.03, max(1 / 300, now - last))
            last = now
            with self._velocity_lock:
                stale = now - self._velocity_updated_at > 0.20
                if stale:
                    self._velocity_target = (0.0, 0.0)
                    self._velocity_current = (0.0, 0.0)
                target_x, target_y = self._velocity_target
                current_x, current_y = self._velocity_current
                tau = self._velocity_smoothing_seconds
                alpha = 1.0 if tau <= 0.001 else 1.0 - math.exp(-dt / tau)
                current_x += (target_x - current_x) * alpha
                current_y += (target_y - current_y) * alpha
                if abs(current_x) < 0.25 and abs(target_x) < 0.01:
                    current_x = 0.0
                if abs(current_y) < 0.25 and abs(target_y) < 0.01:
                    current_y = 0.0
                self._velocity_current = (current_x, current_y)
            try:
                self.move_velocity(current_x, current_y, now)
            except Exception:
                self.stop_velocity()

    def stop_velocity(self) -> None:
        with self._velocity_lock:
            self._velocity_target = (0.0, 0.0)
            self._velocity_current = (0.0, 0.0)
            self._velocity_updated_at = 0.0
            self._last_velocity_move_at = None
            self._velocity_virtual_position = None

    def reset_velocity_clock(self) -> None:
        self.stop_velocity()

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
        self.stop_velocity()
        try:
            self.left_up()
        except Exception:
            self.left_pressed = False

    def close(self) -> None:
        self.release_all()
        self._velocity_stop.set()
        if self._velocity_thread.is_alive():
            self._velocity_thread.join(timeout=0.5)
