from __future__ import annotations

import math
import os
from dataclasses import dataclass

import cv2
import numpy as np

os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
os.environ.setdefault("GLOG_minloglevel", "3")

import mediapipe as mp


# Pontos antropometricos genericos correspondentes a nariz, queixo, olhos e boca.
# O solvePnP elimina a translacao da cabeca e retorna somente sua orientacao 3D.
POSE_IDS = (1, 152, 33, 263, 61, 291)
MODEL_POINTS = np.array(
    [
        (0.0, 0.0, 0.0),
        (0.0, 330.0, -65.0),
        (-225.0, -170.0, -135.0),
        (225.0, -170.0, -135.0),
        (-150.0, 150.0, -125.0),
        (150.0, 150.0, -125.0),
    ],
    dtype=np.float64,
)


@dataclass
class HeadObservation:
    yaw: float
    pitch: float
    roll: float
    landmarks: object
    nose: tuple[int, int]


def rotation_matrix_to_euler(rotation: np.ndarray) -> tuple[float, float, float]:
    """Retorna pitch, yaw e roll em graus para R = Rz * Ry * Rx."""
    sy = math.hypot(float(rotation[0, 0]), float(rotation[1, 0]))
    if sy > 1e-6:
        pitch = math.atan2(float(rotation[2, 1]), float(rotation[2, 2]))
        yaw = math.atan2(-float(rotation[2, 0]), sy)
        roll = math.atan2(float(rotation[1, 0]), float(rotation[0, 0]))
    else:
        pitch = math.atan2(-float(rotation[1, 2]), float(rotation[1, 1]))
        yaw = math.atan2(-float(rotation[2, 0]), sy)
        roll = 0.0
    return tuple(math.degrees(v) for v in (pitch, yaw, roll))


def estimate_pose(image_points: np.ndarray, frame_size: tuple[int, int]) -> tuple[float, float, float] | None:
    """Estima (yaw, pitch, roll) a partir dos seis pontos 2D do rosto."""
    height, width = frame_size
    focal = float(width)
    camera = np.array(
        ((focal, 0.0, width / 2.0), (0.0, focal, height / 2.0), (0.0, 0.0, 1.0)),
        dtype=np.float64,
    )
    try:
        ok, rotation_vector, _translation = cv2.solvePnP(
            MODEL_POINTS,
            np.asarray(image_points, dtype=np.float64),
            camera,
            np.zeros((4, 1), dtype=np.float64),
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
    except cv2.error:
        return None
    if not ok:
        return None
    rotation, _ = cv2.Rodrigues(rotation_vector)
    pitch, yaw, roll = rotation_matrix_to_euler(rotation)
    if not all(math.isfinite(value) for value in (pitch, yaw, roll)):
        return None
    return yaw, pitch, roll


class HeadTracker:
    def __init__(self, settings: dict) -> None:
        self.face_api = mp.solutions.face_mesh
        self.drawer = mp.solutions.drawing_utils
        self.settings = settings
        self.face_mesh = self._new_tracker(settings)

    def _new_tracker(self, settings: dict):
        return self.face_api.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=False,
            min_detection_confidence=float(settings.get("detection_confidence", 0.60)),
            min_tracking_confidence=float(settings.get("tracking_confidence", 0.60)),
        )

    def update_settings(self, settings: dict) -> None:
        structural = any(
            self.settings.get(key) != settings.get(key)
            for key in ("detection_confidence", "tracking_confidence")
        )
        self.settings = settings
        if structural:
            old = self.face_mesh
            self.face_mesh = self._new_tracker(settings)
            old.close()

    def process(self, rgb_frame) -> HeadObservation | None:
        was_writeable = rgb_frame.flags.writeable
        rgb_frame.flags.writeable = False
        try:
            result = self.face_mesh.process(rgb_frame)
        finally:
            rgb_frame.flags.writeable = was_writeable
        if not result.multi_face_landmarks:
            return None
        landmarks = result.multi_face_landmarks[0]
        height, width = rgb_frame.shape[:2]
        points = landmarks.landmark
        image_points = np.array([(points[i].x * width, points[i].y * height) for i in POSE_IDS])
        pose = estimate_pose(image_points, (height, width))
        if pose is None:
            return None
        yaw, pitch, roll = pose
        nose = (int(points[1].x * width), int(points[1].y * height))
        return HeadObservation(yaw, pitch, roll, landmarks, nose)

    def draw(self, frame, observation: HeadObservation | None) -> None:
        if observation is None:
            return
        self.drawer.draw_landmarks(
            image=frame,
            landmark_list=observation.landmarks,
            connections=self.face_api.FACEMESH_CONTOURS,
            landmark_drawing_spec=None,
            connection_drawing_spec=self.drawer.DrawingSpec(color=(100, 220, 255), thickness=1, circle_radius=1),
        )
        length = 75
        dx = int(math.sin(math.radians(observation.yaw)) * length * 2.0)
        dy = int(math.sin(math.radians(observation.pitch)) * length * 2.0)
        cv2.arrowedLine(frame, observation.nose, (observation.nose[0] + dx, observation.nose[1] + dy), (0, 255, 255), 2, tipLength=0.2)

    def close(self) -> None:
        self.face_mesh.close()
