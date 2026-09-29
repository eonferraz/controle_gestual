import math

import cv2
import numpy as np

from head_control import head_motion
from head_tracker import MODEL_POINTS, estimate_pose


def _settings(**overrides):
    settings = {
        "neutral_yaw_degrees": 2.0,
        "neutral_pitch_degrees": -1.0,
        "yaw_deadzone_degrees": 3.0,
        "pitch_deadzone_degrees": 2.0,
        "yaw_full_speed_degrees": 13.0,
        "pitch_full_speed_degrees": 12.0,
        "max_speed_px_per_second": 1000.0,
        "response_curve": 1.0,
        "invert_horizontal": False,
        "invert_vertical": False,
    }
    settings.update(overrides)
    return settings


def test_head_motion_has_neutral_deadzone():
    motion = head_motion(4.5, 0.5, _settings())
    assert motion.velocity_x == 0.0
    assert motion.velocity_y == 0.0


def test_head_motion_uses_angle_as_directional_velocity():
    motion = head_motion(10.0, -7.0, _settings())
    assert 0.0 < motion.velocity_x < 1000.0
    assert -1000.0 < motion.velocity_y < 0.0
    full = head_motion(50.0, 50.0, _settings())
    assert full.velocity_x == 1000.0
    assert full.velocity_y == 1000.0


def test_head_motion_can_invert_axes():
    motion = head_motion(10.0, 7.0, _settings(invert_horizontal=True, invert_vertical=True))
    assert motion.velocity_x < 0.0
    assert motion.velocity_y < 0.0


def _rotation_matrix(pitch, yaw, roll):
    pitch, yaw, roll = map(math.radians, (pitch, yaw, roll))
    rx = np.array(((1, 0, 0), (0, math.cos(pitch), -math.sin(pitch)), (0, math.sin(pitch), math.cos(pitch))))
    ry = np.array(((math.cos(yaw), 0, math.sin(yaw)), (0, 1, 0), (-math.sin(yaw), 0, math.cos(yaw))))
    rz = np.array(((math.cos(roll), -math.sin(roll), 0), (math.sin(roll), math.cos(roll), 0), (0, 0, 1)))
    return rz @ ry @ rx


def test_pose_estimation_recovers_projected_angles():
    width, height = 640, 360
    camera = np.array(((width, 0, width / 2), (0, width, height / 2), (0, 0, 1)), dtype=np.float64)
    rotation_vector, _ = cv2.Rodrigues(_rotation_matrix(9.0, -17.0, 4.0))
    points, _ = cv2.projectPoints(
        MODEL_POINTS,
        rotation_vector,
        np.array(((0.0,), (0.0,), (1400.0,))),
        camera,
        np.zeros((4, 1)),
    )
    yaw, pitch, roll = estimate_pose(points.reshape(-1, 2), (height, width))
    assert abs(yaw - (-17.0)) < 0.2
    assert abs(pitch - 9.0) < 0.2
    assert abs(roll - 4.0) < 0.2
