from __future__ import annotations

import math
import os
from dataclasses import dataclass

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "3")

import mediapipe as mp


def _distance(a, b) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


def _palm_center(points) -> tuple[float, float]:
    ids = (0, 5, 9, 13, 17)
    return sum(points[i].x for i in ids) / len(ids), sum(points[i].y for i in ids) / len(ids)


@dataclass
class HandObservation:
    center: tuple[float, float]
    palm_size: float
    handedness: str | None
    landmarks: object
    gesture: str
    index_pinch_ratio: float
    middle_pinch_ratio: float
    tip_distance_ratio: float
    v_gap_ratio: float
    openness_score: float


class HandTracker:
    GESTURES = (
        "INDEX_PINCH",
        "MIDDLE_PINCH",
        "FIST",
        "V_SIGN",
        "SPOCK",
        "THUMB_PINKY",
        "INDEX_ONLY",
        "THUMBS_UP",
        "OPEN_PALM",
        "NEUTRAL",
    )

    def __init__(self, settings: dict) -> None:
        self.hands_api = mp.solutions.hands
        self.drawer = mp.solutions.drawing_utils
        self.settings = settings
        self.hands = self._new_hands(settings)

    def _new_hands(self, settings: dict):
        return self.hands_api.Hands(
            max_num_hands=min(2, max(1, int(settings.get("max_hands", 2)))),
            model_complexity=min(1, max(0, int(settings.get("model_complexity", 0)))),
            min_detection_confidence=float(settings.get("detection_confidence", 0.65)),
            min_tracking_confidence=float(settings.get("tracking_confidence", 0.65)),
        )

    def update_settings(self, settings: dict) -> None:
        structural = any(
            self.settings.get(key) != settings.get(key)
            for key in ("max_hands", "model_complexity", "detection_confidence", "tracking_confidence")
        )
        self.settings = settings
        if structural:
            old = self.hands
            self.hands = self._new_hands(settings)
            old.close()

    def process_all(self, rgb_frame) -> list[HandObservation]:
        # O MediaPipe pode reutilizar o buffer de entrada quando ele é marcado
        # como somente leitura, evitando uma cópia interna por frame.
        was_writeable = rgb_frame.flags.writeable
        rgb_frame.flags.writeable = False
        try:
            result = self.hands.process(rgb_frame)
        finally:
            rgb_frame.flags.writeable = was_writeable
        if not result.multi_hand_landmarks:
            return []
        handed = getattr(result, "multi_handedness", None) or []
        observations: list[HandObservation] = []
        for idx, landmarks in enumerate(result.multi_hand_landmarks):
            label = None
            try:
                label = handed[idx].classification[0].label.lower()
            except Exception:
                pass
            observations.append(self._observation(landmarks, label))
        return observations

    def _observation(self, landmarks, handedness: str | None) -> HandObservation:
        p = landmarks.landmark
        palm = max(_distance(p[5], p[17]), 0.035)

        def extended(tip: int, pip: int, mcp: int) -> bool:
            wrist = p[0]
            return (
                _distance(p[tip], wrist) > _distance(p[pip], wrist) + palm * 0.10
                and _distance(p[tip], p[mcp]) > _distance(p[pip], p[mcp])
            )

        index = extended(8, 6, 5)
        middle = extended(12, 10, 9)
        ring = extended(16, 14, 13)
        pinky = extended(20, 18, 17)
        thumb = _distance(p[4], p[0]) > _distance(p[3], p[0]) + palm * 0.05
        index_pinch = _distance(p[4], p[8]) / palm
        middle_pinch = _distance(p[4], p[12]) / palm

        gap_im = _distance(p[8], p[12]) / palm
        gap_mr = _distance(p[12], p[16]) / palm
        gap_rp = _distance(p[16], p[20]) / palm
        tip_distance_ratio = sum(_distance(p[i], p[0]) / palm for i in (8, 12, 16, 20)) / 4.0
        openness_score = (int(index) + int(middle) + int(ring) + int(pinky) + int(thumb)) / 5.0

        open_four = index and middle and ring and pinky
        legacy_fist = not index and not middle and not ring and not pinky and not thumb
        v_gap_threshold = float(self.settings.get("v_gap_threshold", 0.68))
        v_sign = index and middle and not ring and not pinky and gap_im >= v_gap_threshold
        spock = open_four and thumb and gap_mr >= 0.52 and gap_mr >= max(gap_im, gap_rp) * 1.22
        thumb_pinky = thumb and pinky and not index and not middle and not ring
        index_only = index and not middle and not ring and not pinky and not thumb
        thumbs_up = thumb and not index and not middle and not ring and not pinky and p[4].y < p[3].y

        shape_calibrated = bool(self.settings.get("shape_calibrated", False))
        if shape_calibrated:
            fist_limit = float(self.settings.get("fist_tip_distance_max_ratio", 1.55))
            open_limit = float(self.settings.get("open_tip_distance_min_ratio", 2.05))
            fist = legacy_fist or (tip_distance_ratio <= fist_limit and openness_score <= 0.20)
            open_palm = open_four and thumb and not spock and tip_distance_ratio >= open_limit
        else:
            fist = legacy_fist
            open_palm = open_four and thumb and not spock

        index_pinch_threshold = float(self.settings.get("index_pinch_threshold", 0.48))
        middle_pinch_threshold = float(self.settings.get("middle_pinch_threshold", 0.50))
        if index_pinch <= index_pinch_threshold:
            gesture = "INDEX_PINCH"
        elif middle_pinch <= middle_pinch_threshold and index_pinch >= max(0.60, index_pinch_threshold + 0.10):
            gesture = "MIDDLE_PINCH"
        elif fist:
            gesture = "FIST"
        elif spock:
            gesture = "SPOCK"
        elif v_sign:
            gesture = "V_SIGN"
        elif thumb_pinky:
            gesture = "THUMB_PINKY"
        elif index_only:
            gesture = "INDEX_ONLY"
        elif thumbs_up:
            gesture = "THUMBS_UP"
        elif open_palm:
            gesture = "OPEN_PALM"
        else:
            gesture = "NEUTRAL"

        return HandObservation(
            center=_palm_center(p),
            palm_size=palm,
            handedness=handedness,
            landmarks=landmarks,
            gesture=gesture,
            index_pinch_ratio=index_pinch,
            middle_pinch_ratio=middle_pinch,
            tip_distance_ratio=tip_distance_ratio,
            v_gap_ratio=gap_im,
            openness_score=openness_score,
        )

    def draw(self, frame, observations: list[HandObservation]) -> None:
        for obs in observations:
            self.drawer.draw_landmarks(frame, obs.landmarks, self.hands_api.HAND_CONNECTIONS)

    def close(self) -> None:
        self.hands.close()
