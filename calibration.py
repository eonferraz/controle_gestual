from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CALIBRATION_FILE = ROOT / "calibracao_maos.json"


@dataclass
class HandCalibration:
    center: tuple[float, float] = (0.5, 0.5)
    left: tuple[float, float] = (0.18, 0.5)
    right: tuple[float, float] = (0.82, 0.5)
    top: tuple[float, float] = (0.5, 0.18)
    bottom: tuple[float, float] = (0.5, 0.82)

    @classmethod
    def load(cls, path: Path = CALIBRATION_FILE) -> "HandCalibration":
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls(**{k: tuple(data[k]) for k in ("center", "left", "right", "top", "bottom") if k in data})
        except Exception:
            return cls()

    def save(self, path: Path = CALIBRATION_FILE) -> None:
        path.write_text(
            json.dumps({
                "center": self.center,
                "left": self.left,
                "right": self.right,
                "top": self.top,
                "bottom": self.bottom,
            }, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def median(samples: list[tuple[float, float]]) -> tuple[float, float]:
        return statistics.median(p[0] for p in samples), statistics.median(p[1] for p in samples)

    def validate(self) -> tuple[bool, str]:
        horizontal = abs(self.right[0] - self.left[0])
        vertical = abs(self.bottom[1] - self.top[1])
        if horizontal < 0.08:
            return False, "Movimento horizontal pequeno demais. Refaca a calibracao abrindo mais o movimento."
        if vertical < 0.08:
            return False, "Movimento vertical pequeno demais. Refaca a calibracao abrindo mais o movimento."
        return True, "OK"

    def map_to_screen(self, point: tuple[float, float], screen, range_percent: float = 70.0) -> tuple[float, float]:
        percent = min(100.0, max(10.0, float(range_percent))) / 100.0
        cx, cy = self.center
        left_span = max(0.025, abs(cx - self.left[0]) * percent)
        right_span = max(0.025, abs(self.right[0] - cx) * percent)
        top_span = max(0.025, abs(cy - self.top[1]) * percent)
        bottom_span = max(0.025, abs(self.bottom[1] - cy) * percent)

        if point[0] <= cx:
            nx = 0.5 * (point[0] - (cx - left_span)) / left_span
        else:
            nx = 0.5 + 0.5 * (point[0] - cx) / right_span
        if point[1] <= cy:
            ny = 0.5 * (point[1] - (cy - top_span)) / top_span
        else:
            ny = 0.5 + 0.5 * (point[1] - cy) / bottom_span

        nx = min(1.0, max(0.0, nx))
        ny = min(1.0, max(0.0, ny))
        return (
            screen.left + nx * max(1, screen.width - 1),
            screen.top + ny * max(1, screen.height - 1),
        )
