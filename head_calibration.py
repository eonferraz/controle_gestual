from __future__ import annotations

import copy
import statistics


REQUIRED_STAGES = ("center", "right", "left", "up", "down")


def _median(samples: list[tuple[float, float]]) -> tuple[float, float]:
    if not samples:
        raise ValueError("Etapa sem amostras válidas")
    return (
        statistics.median(value[0] for value in samples),
        statistics.median(value[1] for value in samples),
    )


def calculate_head_calibration(samples: dict[str, list[tuple[float, float]]], config: dict) -> tuple[dict, dict]:
    """Calcula neutro, sentido dos eixos, zonas mortas e amplitudes angulares."""
    missing = [stage for stage in REQUIRED_STAGES if not samples.get(stage)]
    if missing:
        raise ValueError(f"Faltam amostras: {', '.join(missing)}")

    poses = {stage: _median(samples[stage]) for stage in REQUIRED_STAGES}
    center_yaw, center_pitch = poses["center"]
    right_delta = poses["right"][0] - center_yaw
    left_delta = poses["left"][0] - center_yaw
    up_delta = poses["up"][1] - center_pitch
    down_delta = poses["down"][1] - center_pitch

    minimum_turn = 4.0
    if min(abs(right_delta), abs(left_delta)) < minimum_turn or right_delta * left_delta >= 0:
        raise ValueError("Os movimentos direita/esquerda não ficaram distintos. Gire mais o rosto e repita")
    if min(abs(up_delta), abs(down_delta)) < minimum_turn or up_delta * down_delta >= 0:
        raise ValueError("Os movimentos cima/baixo não ficaram distintos. Incline mais o rosto e repita")

    center_samples = samples["center"]
    yaw_noise = statistics.pstdev(value[0] for value in center_samples) if len(center_samples) > 1 else 0.0
    pitch_noise = statistics.pstdev(value[1] for value in center_samples) if len(center_samples) > 1 else 0.0
    yaw_deadzone = min(7.0, max(1.8, yaw_noise * 3.0 + 0.8))
    pitch_deadzone = min(7.0, max(1.8, pitch_noise * 3.0 + 0.8))

    yaw_range = min(abs(right_delta), abs(left_delta))
    pitch_range = min(abs(up_delta), abs(down_delta))
    yaw_full = min(40.0, max(8.0, yaw_deadzone + 2.0, yaw_range * 0.82))
    pitch_full = min(35.0, max(8.0, pitch_deadzone + 2.0, pitch_range * 0.82))

    updated = copy.deepcopy(config)
    head = updated.setdefault("head", {})
    head.update(
        {
            "neutral_yaw_degrees": center_yaw,
            "neutral_pitch_degrees": center_pitch,
            # Olhar para a direita deve gerar X positivo; olhar para baixo, Y positivo.
            "invert_horizontal": right_delta < 0,
            "invert_vertical": down_delta < 0,
            "yaw_deadzone_degrees": yaw_deadzone,
            "pitch_deadzone_degrees": pitch_deadzone,
            "yaw_full_speed_degrees": yaw_full,
            "pitch_full_speed_degrees": pitch_full,
        }
    )
    summary = {
        "neutral_yaw_degrees": center_yaw,
        "neutral_pitch_degrees": center_pitch,
        "invert_horizontal": right_delta < 0,
        "invert_vertical": down_delta < 0,
        "yaw_deadzone_degrees": yaw_deadzone,
        "pitch_deadzone_degrees": pitch_deadzone,
        "yaw_full_speed_degrees": yaw_full,
        "pitch_full_speed_degrees": pitch_full,
        "right_delta": right_delta,
        "left_delta": left_delta,
        "up_delta": up_delta,
        "down_delta": down_delta,
    }
    return updated, summary
