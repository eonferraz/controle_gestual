from __future__ import annotations

import copy
import statistics


def _median(samples: list[dict], key: str) -> float | None:
    values = [float(s[key]) for s in samples if s.get(key) is not None]
    return statistics.median(values) if values else None


def calculate_gesture_calibration(samples: dict[str, list[dict]], config: dict) -> tuple[dict, dict[str, float]]:
    """Calcula limiares pessoais sem depender da UI ou do MediaPipe.

    Retorna uma cópia da configuração e um resumo dos valores calculados.
    """
    open_tip = _median(samples.get("open", []), "tip")
    fist_tip = _median(samples.get("fist", []), "tip")
    open_idx = _median(samples.get("open", []), "idx")
    pinch_idx = _median(samples.get("index", []), "idx")
    open_mid = _median(samples.get("open", []), "mid")
    pinch_mid = _median(samples.get("middle", []), "mid")
    v_gap = _median(samples.get("v", []), "vgap")
    two = _median(samples.get("together", []), "two")

    needed = (open_tip, fist_tip, open_idx, pinch_idx, open_mid, pinch_mid, v_gap, two)
    if any(v is None for v in needed):
        raise ValueError("faltaram métricas válidas")
    assert open_tip is not None and fist_tip is not None
    assert open_idx is not None and pinch_idx is not None
    assert open_mid is not None and pinch_mid is not None
    assert v_gap is not None and two is not None

    if open_tip <= fist_tip + 0.03:
        raise ValueError("palma aberta e punho ficaram parecidos demais; repita as duas etapas")
    if open_idx <= pinch_idx + 0.05:
        raise ValueError("a pinça do indicador não ficou distinta da palma aberta")
    if open_mid <= pinch_mid + 0.05:
        raise ValueError("a pinça do médio não ficou distinta da palma aberta")

    updated = copy.deepcopy(config)
    t = updated["tracking"]
    t["index_pinch_threshold"] = max(0.30, min(0.75, (pinch_idx + open_idx) / 2))
    t["middle_pinch_threshold"] = max(0.30, min(0.75, (pinch_mid + open_mid) / 2))
    gap = max(0.05, open_tip - fist_tip)
    t["fist_tip_distance_max_ratio"] = fist_tip + gap * 0.45
    t["open_tip_distance_min_ratio"] = fist_tip + gap * 0.55
    t["v_gap_threshold"] = max(0.30, min(1.20, v_gap * 0.78))
    t["shape_calibrated"] = True
    updated["bimanual"]["together_distance_ratio"] = max(0.60, min(3.20, two * 1.22))

    summary = {
        "index_pinch_threshold": float(t["index_pinch_threshold"]),
        "middle_pinch_threshold": float(t["middle_pinch_threshold"]),
        "v_gap_threshold": float(t["v_gap_threshold"]),
        "fist_tip_distance_max_ratio": float(t["fist_tip_distance_max_ratio"]),
        "open_tip_distance_min_ratio": float(t["open_tip_distance_min_ratio"]),
        "together_distance_ratio": float(updated["bimanual"]["together_distance_ratio"]),
    }
    return updated, summary
