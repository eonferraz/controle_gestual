from __future__ import annotations

import copy
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROFILE_FILE = ROOT / "perfis.json"

BUILTIN_PROFILES: dict[str, dict] = {
    "Equilibrado": {
        "cursor": {
            "movement_range_percent": 70,
            "max_speed_px_per_second": 4200,
            "min_speed_px_per_second": 900,
            "deadzone_pixels": 2.0,
            "stationary_deadzone_multiplier": 2.0,
            "hand_speed_for_max": 1.25,
            "acceleration_curve": 0.78,
            "one_euro_min_cutoff": 0.85,
            "one_euro_beta": 0.70,
        },
        "tracking": {
            "gesture_confirmation_seconds": 0.08,
            "gesture_release_seconds": 0.08,
            "hand_loss_grace_seconds": 0.18,
        },
        "actions": {
            "drag_hold_seconds": 0.38,
            "click_cooldown_seconds": 0.14,
        },
    },
    "Precisão": {
        "cursor": {
            "movement_range_percent": 88,
            "max_speed_px_per_second": 3000,
            "min_speed_px_per_second": 620,
            "deadzone_pixels": 2.8,
            "stationary_deadzone_multiplier": 2.4,
            "hand_speed_for_max": 1.40,
            "acceleration_curve": 0.92,
            "one_euro_min_cutoff": 0.55,
            "one_euro_beta": 0.48,
        },
        "tracking": {
            "gesture_confirmation_seconds": 0.10,
            "gesture_release_seconds": 0.10,
            "hand_loss_grace_seconds": 0.22,
        },
        "actions": {
            "drag_hold_seconds": 0.48,
            "click_cooldown_seconds": 0.16,
        },
    },
    "Rápido": {
        "cursor": {
            "movement_range_percent": 55,
            "max_speed_px_per_second": 7200,
            "min_speed_px_per_second": 1350,
            "deadzone_pixels": 1.2,
            "stationary_deadzone_multiplier": 1.6,
            "hand_speed_for_max": 0.95,
            "acceleration_curve": 0.62,
            "one_euro_min_cutoff": 1.25,
            "one_euro_beta": 1.05,
        },
        "tracking": {
            "gesture_confirmation_seconds": 0.055,
            "gesture_release_seconds": 0.06,
            "hand_loss_grace_seconds": 0.14,
        },
        "actions": {
            "drag_hold_seconds": 0.30,
            "click_cooldown_seconds": 0.10,
        },
    },
    "Sofá": {
        "cursor": {
            "movement_range_percent": 45,
            "max_speed_px_per_second": 6000,
            "min_speed_px_per_second": 1100,
            "deadzone_pixels": 3.2,
            "stationary_deadzone_multiplier": 2.6,
            "hand_speed_for_max": 1.00,
            "acceleration_curve": 0.70,
            "one_euro_min_cutoff": 0.70,
            "one_euro_beta": 0.80,
        },
        "tracking": {
            "gesture_confirmation_seconds": 0.11,
            "gesture_release_seconds": 0.12,
            "hand_loss_grace_seconds": 0.28,
            "index_pinch_threshold": 0.54,
            "middle_pinch_threshold": 0.55,
        },
        "actions": {
            "drag_hold_seconds": 0.48,
            "click_cooldown_seconds": 0.18,
        },
    },
}

PROFILE_SECTIONS = (
    "tracking",
    "cursor",
    "head",
    "actions",
    "bimanual",
    "compound",
    "gestures_one_hand",
    "gestures_two_hands",
    "gestures_compound",
)


def _merge_into(target: dict, override: dict) -> dict:
    result = copy.deepcopy(target)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _merge_into(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


class ProfileStore:
    def __init__(self, path: Path = PROFILE_FILE) -> None:
        self.path = path
        self.custom: dict[str, dict] = {}
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}
            self.custom = raw if isinstance(raw, dict) else {}
        except Exception:
            self.custom = {}

    def save(self) -> None:
        self.path.write_text(json.dumps(self.custom, ensure_ascii=False, indent=2), encoding="utf-8")

    def names(self) -> list[str]:
        return list(BUILTIN_PROFILES.keys()) + sorted(self.custom.keys())

    def save_custom(self, name: str, config: dict) -> str:
        name = " ".join(str(name).strip().split())
        if not name:
            raise ValueError("Informe um nome para o perfil.")
        if name in BUILTIN_PROFILES:
            raise ValueError("Esse nome pertence a um perfil padrão.")
        self.custom[name] = {section: copy.deepcopy(config.get(section, {})) for section in PROFILE_SECTIONS}
        self.save()
        return name

    def delete_custom(self, name: str) -> bool:
        if name in self.custom:
            del self.custom[name]
            self.save()
            return True
        return False

    def apply(self, name: str, config: dict) -> dict:
        if name in BUILTIN_PROFILES:
            override = BUILTIN_PROFILES[name]
        elif name in self.custom:
            override = self.custom[name]
        else:
            raise KeyError(name)
        result = _merge_into(config, override)
        result.setdefault("profiles", {})["active"] = name
        return result
