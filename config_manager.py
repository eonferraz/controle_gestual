from __future__ import annotations

import copy
import json
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
CONFIG_FILE = ROOT / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "control": {
        "module": "hands",
    },
    "camera": {
        "scan_limit": 12,
        "scan_interval_seconds": 5.0,
        "scan_while_active": False,
        "width": 640,
        "height": 360,
        "tracking_width": 480,
        "mirror": True,
        "preferred_index": None,
        "startup_grace_seconds": 1.5,
        "read_failure_limit": 12,
    },
    "tracking": {
        "max_hands": 2,
        "model_complexity": 0,
        "detection_confidence": 0.65,
        "tracking_confidence": 0.65,
        "index_pinch_threshold": 0.48,
        "middle_pinch_threshold": 0.50,
        "v_gap_threshold": 0.68,
        "shape_calibrated": False,
        "fist_tip_distance_max_ratio": 1.55,
        "open_tip_distance_min_ratio": 2.05,
        "hand_loss_grace_seconds": 0.18,
        "gesture_confirmation_seconds": 0.08,
        "gesture_release_seconds": 0.08,
        "gesture_hold_seconds": 0.35,
    },
    "cursor": {
        "enabled": True,
        "dominant_hand": "right",
        "movement_range_percent": 70,
        "max_speed_px_per_second": 4200,
        "min_speed_px_per_second": 900,
        "deadzone_pixels": 2.0,
        "adaptive_enabled": True,
        "stationary_deadzone_multiplier": 2.0,
        "hand_speed_for_max": 1.25,
        "acceleration_curve": 0.78,
        "one_euro_min_cutoff": 0.85,
        "one_euro_beta": 0.70,
        "one_euro_d_cutoff": 1.0,
    },
    "head": {
        "detection_confidence": 0.60,
        "tracking_confidence": 0.60,
        "neutral_yaw_degrees": 0.0,
        "neutral_pitch_degrees": 0.0,
        "yaw_deadzone_degrees": 3.5,
        "pitch_deadzone_degrees": 3.0,
        "yaw_full_speed_degrees": 20.0,
        "pitch_full_speed_degrees": 16.0,
        "max_speed_px_per_second": 1650.0,
        "response_curve": 1.35,
        "smoothing_min_cutoff": 0.65,
        "smoothing_beta": 0.08,
        "velocity_smoothing_seconds": 0.08,
        "invert_horizontal": False,
        "invert_vertical": False,
    },
    "actions": {
        "click_cooldown_seconds": 0.14,
        "drag_hold_seconds": 0.38,
        "repeat_seconds": 0.08,
        "scroll_deadzone_ratio": 0.055,
        "scroll_gain": 42,
        "zoom_deadzone_ratio": 0.055,
        "zoom_gain": 34,
    },
    "gestures_one_hand": {
        "INDEX_PINCH": "left_click_drag",
        "MIDDLE_PINCH": "right_click",
        "FIST": "none",
        "V_SIGN": "zoom_vertical",
        "SPOCK": "scroll_vertical",
        "THUMB_PINKY": "pause_toggle",
        "INDEX_ONLY": "none",
        "THUMBS_UP": "none",
        "OPEN_PALM": "none",
    },
    "gestures_two_hands": {
        "TWO_OPEN_PALMS": "none",
        "TWO_FISTS": "none",
        "TWO_INDEX_PINCHES": "none",
        "HANDS_TOGETHER": "none",
        "HANDS_EXPAND": "zoom_in",
        "HANDS_CONTRACT": "zoom_out",
        "HANDS_ROTATE_CW": "none",
        "HANDS_ROTATE_CCW": "none",
    },
    "gestures_compound": {
        "FIST_SWIPE_LEFT": "none",
        "FIST_SWIPE_RIGHT": "none",
        "OPEN_PALM_SWIPE_LEFT": "none",
        "OPEN_PALM_SWIPE_RIGHT": "none",
        "OPEN_PALM_PUSH": "none",
        "OPEN_PALM_PULL": "none",
    },
    "bimanual": {
        "together_distance_ratio": 1.65,
        "motion_velocity_ratio_per_second": 0.75,
        "motion_confirmation_seconds": 0.06,
        "rotation_velocity_degrees_per_second": 95.0,
    },
    "compound": {
        "swipe_velocity_ratio_per_second": 0.95,
        "push_velocity_ratio_per_second": 0.55,
        "confirmation_seconds": 0.04,
        "cooldown_seconds": 0.65,
    },
    "ui": {
        "preview_visible": True,
        "preview_fps": 12,
        "diagnostic_overlay": False,
        "window_width": 1040,
        "window_height": 720,
    },
    "profiles": {
        "active": "Equilibrado",
    },
}


def _deep_merge(defaults: dict[str, Any], loaded: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(defaults)
    for key, value in loaded.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


class ConfigManager:
    def __init__(self, path: Path = CONFIG_FILE) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._data = copy.deepcopy(DEFAULT_CONFIG)
        self.load()

    def load(self) -> dict[str, Any]:
        with self._lock:
            if self.path.exists():
                try:
                    raw = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self._data = _deep_merge(DEFAULT_CONFIG, raw)
                    else:
                        self._data = copy.deepcopy(DEFAULT_CONFIG)
                except (OSError, ValueError):
                    self._data = copy.deepcopy(DEFAULT_CONFIG)
            else:
                self._data = copy.deepcopy(DEFAULT_CONFIG)
                self.save()
            return copy.deepcopy(self._data)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def replace(self, data: dict[str, Any], save: bool = True) -> None:
        with self._lock:
            self._data = _deep_merge(DEFAULT_CONFIG, data)
            if save:
                self.save()

    def update_section(self, section: str, values: dict[str, Any], save: bool = True) -> None:
        with self._lock:
            current = self._data.setdefault(section, {})
            if not isinstance(current, dict):
                current = {}
                self._data[section] = current
            current.update(values)
            if save:
                self.save()

    def save(self) -> None:
        with self._lock:
            self.path.write_text(
                json.dumps(self._data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
