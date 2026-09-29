from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class HeadMotion:
    velocity_x: float
    velocity_y: float
    yaw_offset: float
    pitch_offset: float


def _axis_velocity(offset: float, deadzone: float, full_speed_angle: float, max_speed: float, curve: float) -> float:
    """Transforma um desvio angular em velocidade, preservando uma zona neutra."""
    magnitude = abs(float(offset))
    deadzone = max(0.0, float(deadzone))
    if magnitude <= deadzone:
        return 0.0
    usable_range = max(0.1, float(full_speed_angle) - deadzone)
    normalized = min(1.0, (magnitude - deadzone) / usable_range)
    response = normalized ** max(0.25, float(curve))
    return math.copysign(max(0.0, float(max_speed)) * response, offset)


def head_motion(yaw: float, pitch: float, settings: dict) -> HeadMotion:
    """Calcula a velocidade do cursor usando apenas a orientacao do rosto."""
    yaw_offset = float(yaw) - float(settings.get("neutral_yaw_degrees", 0.0))
    pitch_offset = float(pitch) - float(settings.get("neutral_pitch_degrees", 0.0))
    speed = float(settings.get("max_speed_px_per_second", 1650.0))
    curve = float(settings.get("response_curve", 1.35))
    vx = _axis_velocity(
        yaw_offset,
        float(settings.get("yaw_deadzone_degrees", 3.5)),
        float(settings.get("yaw_full_speed_degrees", 20.0)),
        speed,
        curve,
    )
    vy = _axis_velocity(
        pitch_offset,
        float(settings.get("pitch_deadzone_degrees", 3.0)),
        float(settings.get("pitch_full_speed_degrees", 16.0)),
        speed,
        curve,
    )
    if bool(settings.get("invert_horizontal", False)):
        vx = -vx
    if bool(settings.get("invert_vertical", False)):
        vy = -vy
    return HeadMotion(vx, vy, yaw_offset, pitch_offset)
