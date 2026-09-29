from __future__ import annotations

import os
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import cv2

# Frames pequenos ficam mais rápidos com poucas threads e deixam núcleos livres
# para o MediaPipe e para a interface. Em máquinas de 2 núcleos, respeita o limite.
cv2.setNumThreads(min(4, max(1, os.cpu_count() or 1)))

from calibration import HandCalibration
from camera_manager import DynamicCameraManager
from config_manager import ConfigManager
from gesture_engine import GestureEngine
from head_control import head_motion
from head_tracker import HeadTracker
from hand_tracker import HandObservation, HandTracker
from mouse_controller import MouseController
from native_log_silencer import NativeLogSilencer
from performance_policy import disable_background_throttling, prioritize_current_thread
from temporal import OneEuroFilter


@dataclass
class RuntimeState:
    control_module: str = "hands"
    camera_indexes: list[int] = field(default_factory=list)
    active_camera: int | None = None
    fps: float = 0.0
    hand_count: int = 0
    primary_center: tuple[float, float] | None = None
    primary_handedness: str | None = None
    hand_speed: float = 0.0

    raw_one_hand_gesture: str = "NEUTRAL"
    one_hand_gesture: str = "NEUTRAL"
    one_phase: str = "IDLE"
    one_progress: float = 0.0
    one_candidate: str = "NEUTRAL"

    raw_two_hand_gesture: str = "NEUTRAL"
    two_hand_gesture: str = "NEUTRAL"
    two_phase: str = "IDLE"
    two_progress: float = 0.0
    two_candidate: str = "NEUTRAL"

    raw_compound_gesture: str = "NEUTRAL"
    compound_gesture: str = "NEUTRAL"
    compound_phase: str = "IDLE"
    compound_progress: float = 0.0
    compound_candidate: str = "NEUTRAL"

    active_action: str = "none"
    control_enabled: bool = False
    message: str = "Inicializando"

    index_pinch_ratio: float | None = None
    middle_pinch_ratio: float | None = None
    tip_distance_ratio: float | None = None
    v_gap_ratio: float | None = None
    openness_score: float | None = None
    two_hand_distance_ratio: float | None = None
    two_hand_angle_degrees: float | None = None

    dynamic_deadzone: float = 0.0
    cursor_speed_limit: float = 0.0
    cursor_target_distance: float = 0.0

    face_detected: bool = False
    head_yaw_degrees: float | None = None
    head_pitch_degrees: float | None = None
    head_roll_degrees: float | None = None
    head_yaw_offset: float = 0.0
    head_pitch_offset: float = 0.0
    head_velocity_x: float = 0.0
    head_velocity_y: float = 0.0


class GestureRuntime:
    def __init__(self, config_manager: ConfigManager) -> None:
        self.config_manager = config_manager
        self.commands: queue.Queue = queue.Queue()
        self._lock = threading.RLock()
        self._state = RuntimeState()
        self._preview_lock = threading.Lock()
        self._preview_frame: Any | None = None
        self._preview_seq = 0
        self._stop = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        disable_background_throttling()
        self.thread = threading.Thread(target=self._run, name="GestureRuntime", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.commands.put(("stop", None))
        self._stop.set()
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2.0)

    def command(self, name: str, value=None) -> None:
        self.commands.put((name, value))

    def state(self) -> RuntimeState:
        with self._lock:
            s = self._state
            return RuntimeState(**{
                field_name: (list(getattr(s, field_name)) if field_name == "camera_indexes" else getattr(s, field_name))
                for field_name in RuntimeState.__dataclass_fields__
            })

    def preview(self, last_seq: int = -1) -> tuple[int, Any | None]:
        with self._preview_lock:
            if self._preview_seq == last_seq or self._preview_frame is None:
                return self._preview_seq, None
            # O frame publicado não volta a ser alterado pelo runtime. Retornar a
            # referência evita uma cópia completa a cada atualização da interface.
            return self._preview_seq, self._preview_frame

    def _publish_preview(self, frame: Any | None) -> None:
        with self._preview_lock:
            self._preview_frame = frame
            self._preview_seq += 1

    def _set(self, **kwargs) -> None:
        with self._lock:
            for key, value in kwargs.items():
                setattr(self._state, key, value)

    @staticmethod
    def _resize_for_tracking(frame, width: int):
        h, w = frame.shape[:2]
        if 0 < width < w:
            th = max(1, round(h * width / w))
            frame = cv2.resize(frame, (width, th), interpolation=cv2.INTER_AREA)
        return frame

    @staticmethod
    def _primary(observations: list[HandObservation], dominant: str):
        if not observations:
            return None
        if len(observations) == 1:
            return observations[0]
        for obs in observations:
            if obs.handedness == dominant:
                return obs
        return min(observations, key=lambda o: abs(o.center[0] - 0.5))

    def _run(self) -> None:
        prioritize_current_thread()
        cfg = self.config_manager.snapshot()
        self._set(control_module=str(cfg.get("control", {}).get("module", "hands")))
        mouse = MouseController()
        calibration = HandCalibration.load()
        cameras = DynamicCameraManager(cfg["camera"])
        # Alguns avisos do primeiro frame são emitidos com atraso por threads
        # internas do MediaPipe; seis segundos cobrem construção e aquecimento.
        silencer = NativeLogSilencer(seconds=6.0)
        silencer.start()
        try:
            hand_tracker = HandTracker(cfg["tracking"])
        except Exception:
            silencer.stop()
            raise
        engine = GestureEngine(mouse, cfg)
        head_tracker: HeadTracker | None = None
        filters: dict[str, tuple[OneEuroFilter, OneEuroFilter]] = {}
        head_filters = (
            OneEuroFilter(cfg["head"]["smoothing_min_cutoff"], cfg["head"]["smoothing_beta"], 1.0),
            OneEuroFilter(cfg["head"]["smoothing_min_cutoff"], cfg["head"]["smoothing_beta"], 1.0),
        )

        def filter_pair(key: str):
            if key not in filters:
                filters[key] = (
                    OneEuroFilter(cfg["cursor"]["one_euro_min_cutoff"], cfg["cursor"]["one_euro_beta"], cfg["cursor"]["one_euro_d_cutoff"]),
                    OneEuroFilter(cfg["cursor"]["one_euro_min_cutoff"], cfg["cursor"]["one_euro_beta"], cfg["cursor"]["one_euro_d_cutoff"]),
                )
            return filters[key]

        def reset_filters():
            for fx, fy in filters.values():
                fx.reset(); fy.reset()
            head_filters[0].reset(); head_filters[1].reset()
            mouse.reset_velocity_clock()

        def configure_filters():
            for fx, fy in filters.values():
                fx.configure(cfg["cursor"]["one_euro_min_cutoff"], cfg["cursor"]["one_euro_beta"], cfg["cursor"]["one_euro_d_cutoff"])
            head_filters[0].configure(cfg["head"]["smoothing_min_cutoff"], cfg["head"]["smoothing_beta"], 1.0)
            head_filters[1].configure(cfg["head"]["smoothing_min_cutoff"], cfg["head"]["smoothing_beta"], 1.0)

        screen = mouse.screen_size()
        frame_counter = 0
        fps_started = time.monotonic()
        preview_enabled = bool(cfg["ui"].get("preview_visible", True))
        preview_fps = max(1.0, min(30.0, float(cfg["ui"].get("preview_fps", 12.0))))
        next_preview_at = 0.0
        had_camera_frame = False
        last_primary_center: tuple[float, float] | None = None
        last_primary_at: float | None = None
        hand_speed = 0.0
        latest_head_angles: tuple[float, float] | None = None

        try:
            while not self._stop.is_set():
                # Os avisos do TFLite podem chegar de threads nativas depois
                # que o construtor retorna; por isso a supressão é temporizada.
                silencer.update()
                while True:
                    try:
                        name, value = self.commands.get_nowait()
                    except queue.Empty:
                        break
                    if name == "stop":
                        self._stop.set(); break
                    if name == "toggle_control":
                        engine.toggle_control()
                    elif name == "set_control":
                        engine.set_control(bool(value))
                    elif name == "select_camera":
                        cameras.select(int(value) if value is not None else None)
                        reset_filters(); last_primary_center = None; last_primary_at = None
                    elif name == "refresh_cameras":
                        cameras.refresh(force=True)
                    elif name == "preview":
                        preview_enabled = bool(value)
                        if not preview_enabled:
                            self._publish_preview(None)
                    elif name == "preview_runtime":
                        # Pausa temporária em segundo plano sem descartar o
                        # último frame que a interface já exibiu.
                        preview_enabled = bool(value)
                    elif name == "reload_config":
                        cfg = self.config_manager.load()
                        self._set(control_module=str(cfg.get("control", {}).get("module", "hands")))
                        cameras.update_settings(cfg["camera"])
                        hand_tracker.update_settings(cfg["tracking"])
                        if head_tracker is not None:
                            head_tracker.update_settings(cfg["head"])
                        engine.update_config(cfg)
                        configure_filters()
                        reset_filters(); last_primary_center = None; last_primary_at = None
                        preview_fps = max(1.0, min(30.0, float(cfg["ui"].get("preview_fps", 12.0))))
                    elif name == "calibrate_head" and latest_head_angles is not None:
                        cfg["head"]["neutral_yaw_degrees"] = latest_head_angles[0]
                        cfg["head"]["neutral_pitch_degrees"] = latest_head_angles[1]
                        self.config_manager.replace(cfg)
                        reset_filters()
                    elif name == "reload_calibration":
                        calibration = HandCalibration.load()
                        reset_filters(); last_primary_center = None; last_primary_at = None

                try:
                    frame = cameras.read()
                except Exception:
                    # Uma falha nativa específica do driver não pode encerrar
                    # toda a thread de gestos; descartamos a câmera e deixamos
                    # o gerenciador procurar/reabrir um dispositivo válido.
                    cameras.release_active()
                    cameras.refresh(force=True)
                    frame = None
                if frame is None:
                    if had_camera_frame:
                        self._publish_preview(None); had_camera_frame = False
                    self._set(
                        camera_indexes=cameras.available,
                        active_camera=cameras.active_index,
                        hand_count=0,
                        primary_center=None,
                        primary_handedness=None,
                        hand_speed=0.0,
                        message="Procurando câmera..." if not cameras.available else "Nenhuma câmera ativa",
                    )
                    time.sleep(0.015)
                    continue

                had_camera_frame = True
                if bool(cfg["camera"].get("mirror", True)):
                    frame = cv2.flip(frame, 1)

                tracking_frame = self._resize_for_tracking(frame, int(cfg["camera"].get("tracking_width", 480)))
                rgb = cv2.cvtColor(tracking_frame, cv2.COLOR_BGR2RGB)
                now = time.monotonic()
                module = str(cfg.get("control", {}).get("module", "hands")).lower()
                if module not in {"hands", "head"}:
                    module = "hands"
                head_observation = None
                if module == "head":
                    if head_tracker is None:
                        silencer.start()
                        try:
                            head_tracker = HeadTracker(cfg["head"])
                        except Exception:
                            silencer.stop()
                            raise
                    observations = []
                    head_observation = head_tracker.process(rgb)
                else:
                    observations = hand_tracker.process_all(rgb)

                for slot, obs in enumerate(sorted(observations, key=lambda o: o.center[0])):
                    key = obs.handedness if obs.handedness in {"left", "right"} else f"slot-{slot}"
                    fx, fy = filter_pair(key)
                    obs.center = (fx.filter(obs.center[0], now), fy.filter(obs.center[1], now))

                primary = self._primary(observations, str(cfg["cursor"].get("dominant_hand", "right")).lower())
                move_diag_deadzone = 0.0
                move_diag_speed = 0.0
                move_diag_distance = 0.0
                head_yaw = head_pitch = head_roll = None
                head_yaw_offset = head_pitch_offset = 0.0
                head_velocity_x = head_velocity_y = 0.0
                if module == "hands" and primary is not None:
                    smooth_center = primary.center
                    if last_primary_center is not None and last_primary_at is not None:
                        dt = max(1e-3, now - last_primary_at)
                        instantaneous = ((smooth_center[0] - last_primary_center[0]) ** 2 + (smooth_center[1] - last_primary_center[1]) ** 2) ** 0.5 / dt
                        # EMA leve evita que um único frame altere toda a aceleração.
                        hand_speed = hand_speed * 0.70 + instantaneous * 0.30
                    else:
                        hand_speed = 0.0
                    last_primary_center = smooth_center
                    last_primary_at = now

                    if engine.control_enabled and bool(cfg["cursor"].get("enabled", True)):
                        tx, ty = calibration.map_to_screen(
                            smooth_center,
                            screen,
                            float(cfg["cursor"].get("movement_range_percent", 70)),
                        )
                        md = mouse.move_adaptive(
                            tx,
                            ty,
                            now,
                            hand_speed=hand_speed,
                            max_speed=float(cfg["cursor"].get("max_speed_px_per_second", 4200)),
                            min_speed=float(cfg["cursor"].get("min_speed_px_per_second", 900)),
                            deadzone=float(cfg["cursor"].get("deadzone_pixels", 2.0)),
                            stationary_deadzone_multiplier=float(cfg["cursor"].get("stationary_deadzone_multiplier", 2.0)),
                            hand_speed_for_max=float(cfg["cursor"].get("hand_speed_for_max", 1.25)),
                            acceleration_curve=float(cfg["cursor"].get("acceleration_curve", 0.78)),
                            adaptive_enabled=bool(cfg["cursor"].get("adaptive_enabled", True)),
                        )
                        move_diag_deadzone = md.dynamic_deadzone
                        move_diag_speed = md.speed_limit
                        move_diag_distance = md.target_distance
                elif module == "hands":
                    smooth_center = None
                    last_primary_center = None
                    last_primary_at = None
                    hand_speed = 0.0
                else:
                    smooth_center = None
                    last_primary_center = None
                    last_primary_at = None
                    hand_speed = 0.0
                    if head_observation is not None:
                        head_yaw = head_filters[0].filter(head_observation.yaw, now)
                        head_pitch = head_filters[1].filter(head_observation.pitch, now)
                        head_roll = head_observation.roll
                        latest_head_angles = (head_yaw, head_pitch)
                        motion = head_motion(head_yaw, head_pitch, cfg["head"])
                        head_yaw_offset = motion.yaw_offset
                        head_pitch_offset = motion.pitch_offset
                        head_velocity_x = motion.velocity_x
                        head_velocity_y = motion.velocity_y
                        if engine.control_enabled:
                            mouse.set_velocity(
                                motion.velocity_x,
                                motion.velocity_y,
                                smoothing_seconds=float(cfg["head"].get("velocity_smoothing_seconds", 0.08)),
                            )
                        else:
                            mouse.reset_velocity_clock()
                    else:
                        mouse.reset_velocity_clock()

                output = engine.update(observations, now)

                if preview_enabled and now >= next_preview_at:
                    # O frame de tracking não é mais usado neste ciclo, portanto
                    # pode receber o desenho sem uma alocação/cópia adicional.
                    preview = tracking_frame
                    if module == "head":
                        assert head_tracker is not None
                        head_tracker.draw(preview, head_observation)
                        text = "Cabeca | rosto nao detectado" if head_observation is None else f"Cabeca | yaw {head_yaw:+.1f} | pitch {head_pitch:+.1f}"
                    else:
                        hand_tracker.draw(preview, observations)
                        text = (
                            f"Maos {len(observations)} | {output.one_hand_gesture}/{output.one_phase} | "
                            f"2M {output.two_hand_gesture} | Acao {output.active_action}"
                        )
                    cv2.putText(preview, text, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (255, 255, 255), 1, cv2.LINE_AA)
                    if bool(cfg["ui"].get("diagnostic_overlay", False)) and (primary is not None or head_observation is not None):
                        if module == "head":
                            line2 = f"desvio {head_yaw_offset:+.1f}/{head_pitch_offset:+.1f} | vel {head_velocity_x:+.0f}/{head_velocity_y:+.0f}"
                        else:
                            line2 = f"pinch {primary.index_pinch_ratio:.2f}/{cfg['tracking']['index_pinch_threshold']:.2f} | vel {hand_speed:.2f}"
                        cv2.putText(preview, line2, (8, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (255, 255, 255), 1, cv2.LINE_AA)
                    self._publish_preview(preview)
                    next_preview_at = now + (1.0 / preview_fps)

                frame_counter += 1
                elapsed = now - fps_started
                fps = self._state.fps
                if elapsed >= 1.0:
                    fps = frame_counter / elapsed
                    frame_counter = 0
                    fps_started = now

                self._set(
                    control_module=module,
                    camera_indexes=cameras.available,
                    active_camera=cameras.active_index,
                    fps=fps,
                    hand_count=len(observations),
                    primary_center=smooth_center,
                    primary_handedness=primary.handedness if primary else None,
                    hand_speed=hand_speed,
                    raw_one_hand_gesture=output.raw_one_hand_gesture,
                    one_hand_gesture=output.one_hand_gesture,
                    one_phase=output.one_phase,
                    one_progress=output.one_progress,
                    one_candidate=output.one_candidate,
                    raw_two_hand_gesture=output.raw_two_hand_gesture,
                    two_hand_gesture=output.two_hand_gesture,
                    two_phase=output.two_phase,
                    two_progress=output.two_progress,
                    two_candidate=output.two_candidate,
                    raw_compound_gesture=output.raw_compound_gesture,
                    compound_gesture=output.compound_gesture,
                    compound_phase=output.compound_phase,
                    compound_progress=output.compound_progress,
                    compound_candidate=output.compound_candidate,
                    active_action=output.active_action,
                    control_enabled=output.control_enabled,
                    index_pinch_ratio=primary.index_pinch_ratio if primary else None,
                    middle_pinch_ratio=primary.middle_pinch_ratio if primary else None,
                    tip_distance_ratio=primary.tip_distance_ratio if primary else None,
                    v_gap_ratio=primary.v_gap_ratio if primary else None,
                    openness_score=primary.openness_score if primary else None,
                    two_hand_distance_ratio=output.two_hand_distance_ratio,
                    two_hand_angle_degrees=output.two_hand_angle_degrees,
                    dynamic_deadzone=move_diag_deadzone,
                    cursor_speed_limit=move_diag_speed,
                    cursor_target_distance=move_diag_distance,
                    face_detected=head_observation is not None,
                    head_yaw_degrees=head_yaw,
                    head_pitch_degrees=head_pitch,
                    head_roll_degrees=head_roll,
                    head_yaw_offset=head_yaw_offset,
                    head_pitch_offset=head_pitch_offset,
                    head_velocity_x=head_velocity_x,
                    head_velocity_y=head_velocity_y,
                    message=("Rosto não detectado" if module == "head" and head_observation is None else ("Controle ativo" if output.control_enabled else "Controle pausado")),
                )
        finally:
            silencer.stop()
            engine.close()
            hand_tracker.close()
            if head_tracker is not None:
                head_tracker.close()
            cameras.close()
            mouse.close()
