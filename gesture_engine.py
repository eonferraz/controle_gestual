from __future__ import annotations

import math
from dataclasses import dataclass

from mouse_controller import MouseController
from temporal import GestureStabilizer


ACTION_LABELS = {
    "none": "Nenhuma ação",
    "left_click_drag": "Clique esquerdo / segurar para arrastar",
    "left_click": "Clique esquerdo",
    "right_click": "Clique direito",
    "double_click": "Clique duplo",
    "scroll_vertical": "Rolagem pela altura da mão",
    "zoom_vertical": "Zoom pela altura da mão",
    "scroll_up": "Rolar para cima",
    "scroll_down": "Rolar para baixo",
    "zoom_in": "Zoom in",
    "zoom_out": "Zoom out",
    "pause_toggle": "Ativar / pausar controle",
    "show_desktop": "Mostrar área de trabalho",
    "task_view": "Visão de tarefas",
    "alt_tab": "Alternar janela",
    "next_window": "Próxima janela",
    "previous_window": "Janela anterior",
    "center_cursor": "Centralizar cursor",
}

ONE_HAND_GESTURE_LABELS = {
    "INDEX_PINCH": "Pinça polegar + indicador",
    "MIDDLE_PINCH": "Pinça polegar + médio",
    "FIST": "Punho fechado",
    "V_SIGN": "V com indicador + médio",
    "SPOCK": "Saudação Spock",
    "THUMB_PINKY": "Polegar + mínimo",
    "INDEX_ONLY": "Somente indicador",
    "THUMBS_UP": "Polegar para cima",
    "OPEN_PALM": "Palma aberta",
}

TWO_HAND_GESTURE_LABELS = {
    "TWO_OPEN_PALMS": "Duas palmas abertas",
    "TWO_FISTS": "Dois punhos fechados",
    "TWO_INDEX_PINCHES": "Duas pinças indicador",
    "HANDS_TOGETHER": "Mãos próximas",
    "HANDS_EXPAND": "Afastar as mãos",
    "HANDS_CONTRACT": "Aproximar as mãos",
    "HANDS_ROTATE_CW": "Girar duas mãos - horário",
    "HANDS_ROTATE_CCW": "Girar duas mãos - anti-horário",
}

COMPOUND_GESTURE_LABELS = {
    "FIST_SWIPE_LEFT": "Punho + mover para esquerda",
    "FIST_SWIPE_RIGHT": "Punho + mover para direita",
    "OPEN_PALM_SWIPE_LEFT": "Palma + mover para esquerda",
    "OPEN_PALM_SWIPE_RIGHT": "Palma + mover para direita",
    "OPEN_PALM_PUSH": "Palma + aproximar da câmera",
    "OPEN_PALM_PULL": "Palma + afastar da câmera",
}


@dataclass
class EngineOutput:
    raw_one_hand_gesture: str = "NEUTRAL"
    one_hand_gesture: str = "NEUTRAL"
    raw_two_hand_gesture: str = "NEUTRAL"
    two_hand_gesture: str = "NEUTRAL"
    raw_compound_gesture: str = "NEUTRAL"
    compound_gesture: str = "NEUTRAL"
    active_action: str = "none"
    control_enabled: bool = False
    one_phase: str = "IDLE"
    one_progress: float = 0.0
    one_candidate: str = "NEUTRAL"
    two_phase: str = "IDLE"
    two_progress: float = 0.0
    two_candidate: str = "NEUTRAL"
    compound_phase: str = "IDLE"
    compound_progress: float = 0.0
    compound_candidate: str = "NEUTRAL"
    two_hand_distance_ratio: float | None = None
    two_hand_angle_degrees: float | None = None


class GestureEngine:
    def __init__(self, mouse: MouseController, config: dict) -> None:
        self.mouse = mouse
        self.config = config
        tracking = config["tracking"]
        hold = tracking.get("gesture_hold_seconds", 0.35)
        self.one_stabilizer = GestureStabilizer(tracking["gesture_confirmation_seconds"], tracking["gesture_release_seconds"], hold)
        self.two_stabilizer = GestureStabilizer(
            min(tracking["gesture_confirmation_seconds"], config["bimanual"].get("motion_confirmation_seconds", 0.06)),
            tracking["gesture_release_seconds"],
            hold,
        )
        self.compound_stabilizer = GestureStabilizer(
            config.get("compound", {}).get("confirmation_seconds", 0.04),
            tracking["gesture_release_seconds"],
            hold,
        )
        self.control_enabled = False
        self.last_action_at = 0.0
        self.current_action = "none"
        self.current_action_started = 0.0
        self.vertical_origin_y: float | None = None
        self.dragging = False

        self.previous_two_distance: float | None = None
        self.previous_two_angle: float | None = None
        self.previous_two_at: float | None = None
        self.previous_primary_center: tuple[float, float] | None = None
        self.previous_primary_palm: float | None = None
        self.previous_primary_at: float | None = None
        self.last_compound_at = 0.0

    def update_config(self, config: dict) -> None:
        self.config = config
        t = config["tracking"]
        hold = t.get("gesture_hold_seconds", 0.35)
        self.one_stabilizer.configure(t["gesture_confirmation_seconds"], t["gesture_release_seconds"], hold)
        self.two_stabilizer.configure(
            min(t["gesture_confirmation_seconds"], config["bimanual"].get("motion_confirmation_seconds", 0.06)),
            t["gesture_release_seconds"],
            hold,
        )
        self.compound_stabilizer.configure(
            config.get("compound", {}).get("confirmation_seconds", 0.04),
            t["gesture_release_seconds"],
            hold,
        )

    def toggle_control(self) -> None:
        self.control_enabled = not self.control_enabled
        if not self.control_enabled:
            self._release_action()
            self.mouse.release_all()

    def set_control(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if self.control_enabled != enabled:
            self.toggle_control()

    @staticmethod
    def _primary(observations: list, dominant: str):
        if not observations:
            return None
        if len(observations) == 1:
            return observations[0]
        dominant = str(dominant).lower()
        for obs in observations:
            if obs.handedness == dominant:
                return obs
        return min(observations, key=lambda o: abs(o.center[0] - 0.5))

    @staticmethod
    def _wrap_angle(delta: float) -> float:
        while delta > math.pi:
            delta -= 2 * math.pi
        while delta < -math.pi:
            delta += 2 * math.pi
        return delta

    def classify_two(self, observations: list, now: float) -> tuple[str, float | None, float | None]:
        if len(observations) < 2:
            self.previous_two_distance = None
            self.previous_two_angle = None
            self.previous_two_at = None
            return "NEUTRAL", None, None

        a, b = sorted(observations[:2], key=lambda o: o.center[0])
        if a.gesture == "OPEN_PALM" and b.gesture == "OPEN_PALM":
            static = "TWO_OPEN_PALMS"
        elif a.gesture == "FIST" and b.gesture == "FIST":
            static = "TWO_FISTS"
        elif a.gesture == "INDEX_PINCH" and b.gesture == "INDEX_PINCH":
            static = "TWO_INDEX_PINCHES"
        else:
            static = "NEUTRAL"

        avg_palm = max(0.03, (a.palm_size + b.palm_size) / 2)
        dx = b.center[0] - a.center[0]
        dy = b.center[1] - a.center[1]
        dist = math.hypot(dx, dy) / avg_palm
        angle = math.atan2(dy, dx)
        threshold = float(self.config["bimanual"]["together_distance_ratio"])
        motion_limit = float(self.config["bimanual"]["motion_velocity_ratio_per_second"])
        rotation_limit = math.radians(float(self.config["bimanual"].get("rotation_velocity_degrees_per_second", 95.0)))

        dynamic = "NEUTRAL"
        if self.previous_two_distance is not None and self.previous_two_angle is not None and self.previous_two_at is not None:
            dt = max(1e-3, now - self.previous_two_at)
            distance_velocity = (dist - self.previous_two_distance) / dt
            angle_velocity = self._wrap_angle(angle - self.previous_two_angle) / dt
            if abs(angle_velocity) >= rotation_limit and abs(distance_velocity) < motion_limit * 1.5:
                dynamic = "HANDS_ROTATE_CW" if angle_velocity > 0 else "HANDS_ROTATE_CCW"
            elif distance_velocity >= motion_limit:
                dynamic = "HANDS_EXPAND"
            elif distance_velocity <= -motion_limit:
                dynamic = "HANDS_CONTRACT"

        self.previous_two_distance = dist
        self.previous_two_angle = angle
        self.previous_two_at = now

        if dynamic != "NEUTRAL":
            return dynamic, dist, math.degrees(angle)
        if dist <= threshold:
            return "HANDS_TOGETHER", dist, math.degrees(angle)
        return static, dist, math.degrees(angle)

    def classify_compound(self, primary, stable_one: str, now: float) -> str:
        if primary is None:
            self.previous_primary_center = None
            self.previous_primary_palm = None
            self.previous_primary_at = None
            return "NEUTRAL"

        result = "NEUTRAL"
        prev_center = self.previous_primary_center
        prev_palm = self.previous_primary_palm
        prev_at = self.previous_primary_at
        self.previous_primary_center = primary.center
        self.previous_primary_palm = primary.palm_size
        self.previous_primary_at = now

        cooldown = float(self.config.get("compound", {}).get("cooldown_seconds", 0.65))
        if prev_center is None or prev_palm is None or prev_at is None or now - self.last_compound_at < cooldown:
            return result

        dt = max(1e-3, now - prev_at)
        vx = (primary.center[0] - prev_center[0]) / dt
        vy = (primary.center[1] - prev_center[1]) / dt
        palm_velocity = ((primary.palm_size - prev_palm) / max(0.03, prev_palm)) / dt
        swipe_limit = float(self.config.get("compound", {}).get("swipe_velocity_ratio_per_second", 0.95))
        push_limit = float(self.config.get("compound", {}).get("push_velocity_ratio_per_second", 0.55))

        if stable_one in {"FIST", "OPEN_PALM"} and abs(vx) >= swipe_limit and abs(vx) >= abs(vy) * 1.15:
            prefix = "FIST" if stable_one == "FIST" else "OPEN_PALM"
            result = f"{prefix}_SWIPE_RIGHT" if vx > 0 else f"{prefix}_SWIPE_LEFT"
        elif stable_one == "OPEN_PALM" and palm_velocity >= push_limit:
            result = "OPEN_PALM_PUSH"
        elif stable_one == "OPEN_PALM" and palm_velocity <= -push_limit:
            result = "OPEN_PALM_PULL"
        return result

    def _release_action(self) -> None:
        if self.dragging:
            self.mouse.left_up()
        self.dragging = False
        self.current_action = "none"
        self.current_action_started = 0.0
        self.vertical_origin_y = None

    def _enter_action(self, action: str, now: float, hand) -> None:
        self._release_action()
        self.current_action = action
        self.current_action_started = now
        self.vertical_origin_y = hand.center[1] if hand is not None else None
        cooldown = float(self.config["actions"]["click_cooldown_seconds"])
        if action == "pause_toggle":
            self.control_enabled = not self.control_enabled
            if not self.control_enabled:
                self.mouse.release_all()
            return
        if not self.control_enabled:
            return
        if now - self.last_action_at < cooldown and action in {
            "left_click", "right_click", "double_click", "show_desktop", "task_view", "alt_tab",
            "next_window", "previous_window", "center_cursor"
        }:
            return
        if action == "left_click":
            self.mouse.left_click(); self.last_action_at = now
        elif action == "right_click":
            self.mouse.right_click(); self.last_action_at = now
        elif action == "double_click":
            self.mouse.double_click(); self.last_action_at = now
        elif action == "show_desktop":
            self.mouse.hotkey("win", "d"); self.last_action_at = now
        elif action == "task_view":
            self.mouse.hotkey("win", "tab"); self.last_action_at = now
        elif action in {"alt_tab", "next_window"}:
            self.mouse.hotkey("alt", "tab"); self.last_action_at = now
        elif action == "previous_window":
            self.mouse.hotkey("alt", "shift", "tab"); self.last_action_at = now
        elif action == "center_cursor":
            self.mouse.center_cursor(); self.last_action_at = now
        elif action == "zoom_in":
            self.mouse.zoom(2); self.last_action_at = now
        elif action == "zoom_out":
            self.mouse.zoom(-2); self.last_action_at = now
        elif action == "scroll_up":
            self.mouse.scroll(3); self.last_action_at = now
        elif action == "scroll_down":
            self.mouse.scroll(-3); self.last_action_at = now

    def _hold_action(self, now: float, hand) -> None:
        action = self.current_action
        if not self.control_enabled or action == "none":
            return
        cfg = self.config["actions"]
        repeat = max(0.03, float(cfg["repeat_seconds"]))
        if action == "left_click_drag":
            hold = max(0.08, float(cfg["drag_hold_seconds"]))
            if not self.dragging and now - self.current_action_started >= hold:
                self.mouse.left_down()
                self.dragging = True
            return
        if hand is None:
            return
        if action in {"scroll_vertical", "zoom_vertical"}:
            if self.vertical_origin_y is None:
                self.vertical_origin_y = hand.center[1]
                return
            if now - self.last_action_at < repeat:
                return
            delta = self.vertical_origin_y - hand.center[1]
            if action == "scroll_vertical":
                deadzone = float(cfg["scroll_deadzone_ratio"])
                gain = float(cfg["scroll_gain"])
                if abs(delta) > deadzone:
                    steps = max(1, int((abs(delta) - deadzone) * gain)) * (1 if delta > 0 else -1)
                    self.mouse.scroll(steps)
                    self.last_action_at = now
            else:
                deadzone = float(cfg["zoom_deadzone_ratio"])
                gain = float(cfg["zoom_gain"])
                if abs(delta) > deadzone:
                    steps = max(1, int((abs(delta) - deadzone) * gain)) * (1 if delta > 0 else -1)
                    self.mouse.zoom(steps)
                    self.last_action_at = now
        elif action in {"scroll_up", "scroll_down", "zoom_in", "zoom_out"} and now - self.last_action_at >= repeat:
            if action == "scroll_up": self.mouse.scroll(3)
            elif action == "scroll_down": self.mouse.scroll(-3)
            elif action == "zoom_in": self.mouse.zoom(2)
            else: self.mouse.zoom(-2)
            self.last_action_at = now

    def _exit_action(self, now: float) -> None:
        action = self.current_action
        if action == "left_click_drag" and not self.dragging and self.control_enabled:
            cooldown = float(self.config["actions"]["click_cooldown_seconds"])
            if now - self.last_action_at >= cooldown:
                self.mouse.left_click()
                self.last_action_at = now
        self._release_action()

    def update(self, observations: list, now: float) -> EngineOutput:
        tracking = self.config["tracking"]
        grace = float(tracking["hand_loss_grace_seconds"])
        dominant = self.config["cursor"]["dominant_hand"]
        primary = self._primary(observations, dominant)
        raw_one = primary.gesture if primary else "NEUTRAL"
        raw_two, two_distance, two_angle = self.classify_two(observations, now)

        if primary:
            one, _, _ = self.one_stabilizer.update(raw_one, now)
        else:
            one, _, _ = self.one_stabilizer.missing(now, grace)
        if len(observations) >= 2:
            two, _, _ = self.two_stabilizer.update(raw_two, now)
        else:
            two, _, _ = self.two_stabilizer.missing(now, grace)

        raw_compound = self.classify_compound(primary, one, now)
        if primary:
            compound, compound_entered, _ = self.compound_stabilizer.update(raw_compound, now)
        else:
            compound, compound_entered, _ = self.compound_stabilizer.missing(now, grace)
        if compound_entered:
            self.last_compound_at = now

        two_action = self.config["gestures_two_hands"].get(two, "none") if two != "NEUTRAL" else "none"
        compound_action = self.config.get("gestures_compound", {}).get(compound, "none") if compound != "NEUTRAL" else "none"
        one_action = self.config["gestures_one_hand"].get(one, "none") if one != "NEUTRAL" else "none"

        if two_action != "none":
            desired_action = two_action
        elif compound_action != "none":
            desired_action = compound_action
        else:
            desired_action = one_action

        if desired_action != self.current_action:
            if self.current_action != "none":
                self._exit_action(now)
            if desired_action != "none":
                self._enter_action(desired_action, now, primary)
        else:
            self._hold_action(now, primary)

        d1 = self.one_stabilizer.diagnostic(now)
        d2 = self.two_stabilizer.diagnostic(now)
        dc = self.compound_stabilizer.diagnostic(now)
        return EngineOutput(
            raw_one_hand_gesture=raw_one,
            one_hand_gesture=one,
            raw_two_hand_gesture=raw_two,
            two_hand_gesture=two,
            raw_compound_gesture=raw_compound,
            compound_gesture=compound,
            active_action=self.current_action,
            control_enabled=self.control_enabled,
            one_phase=str(d1["phase"]),
            one_progress=float(d1["progress"]),
            one_candidate=str(d1["candidate"]),
            two_phase=str(d2["phase"]),
            two_progress=float(d2["progress"]),
            two_candidate=str(d2["candidate"]),
            compound_phase=str(dc["phase"]),
            compound_progress=float(dc["progress"]),
            compound_candidate=str(dc["candidate"]),
            two_hand_distance_ratio=two_distance,
            two_hand_angle_degrees=two_angle,
        )

    def close(self) -> None:
        self._release_action()
        self.mouse.release_all()
