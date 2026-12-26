"""Application core: BoardEngine orchestrating camera, calibration, tracking, smoothing, and OS control.

This module has ZERO direct dependencies on OpenCV, MediaPipe, pynput, FastAPI, or filesystem I/O.
All infrastructure capabilities are injected via outbound ports.
"""

from __future__ import annotations

import statistics
import threading
import time
from typing import Any

from backend.domain.models import (
    BoardSettings,
    CalibrationData,
    COLOR_PRESETS,
    HSVColorRange,
    TrackResult,
)
from backend.ports.outbound import (
    CalibrationRepositoryPort,
    CalibratorPort,
    CameraPort,
    ColorTrackerPort,
    FrameEncoderPort,
    HandTrackerPort,
    OSMousePort,
    PointerSmootherPort,
    SettingsRepositoryPort,
)


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(value)))


def _median_corners(samples: list[list[list[float]]]) -> list[list[float]]:
    """Compute element-wise median across N 4-corner calibration samples (pure Python)."""
    result: list[list[float]] = []
    for corner_idx in range(4):
        xs = [sample[corner_idx][0] for sample in samples]
        ys = [sample[corner_idx][1] for sample in samples]
        result.append([float(statistics.median(xs)), float(statistics.median(ys))])
    return result


class BoardEngine:
    """Hexagonal application service implementing BoardServicePort."""

    ARUCO_SAMPLES_REQUIRED = 6

    def __init__(
        self,
        *,
        settings_repo: SettingsRepositoryPort,
        calibration_repo: CalibrationRepositoryPort,
        camera: CameraPort,
        calibrator: CalibratorPort,
        hand_tracker: HandTrackerPort,
        color_tracker: ColorTrackerPort,
        smoother: PointerSmootherPort,
        os_mouse: OSMousePort,
        frame_encoder: FrameEncoderPort,
    ) -> None:
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        self._settings_repo = settings_repo
        self._calibration_repo = calibration_repo
        self.camera = camera
        self.calibrator = calibrator
        self.hand_tracker = hand_tracker
        self.color_tracker = color_tracker
        self.smoother = smoother
        self.os_mouse = os_mouse
        self._frame_encoder = frame_encoder

        self.settings: BoardSettings = self._settings_repo.load()
        self.smoother.update_params(
            min_cutoff=self.settings.smoothing_min_cutoff,
            beta=self.settings.smoothing_beta,
        )

        # ArUco auto-calibration state
        self._aruco_scanning: bool = False
        self._aruco_detected_ids: list[int] = []
        self._aruco_samples: list[list[list[float]]] = []

        # Latest snapshots
        self._latest_raw_frame: Any | None = None
        self._latest_jpeg: bytes | None = None
        self._latest_packet: dict[str, Any] = {
            "type": "tracking",
            "detected": False,
            "source": "none",
            "x": 0.5,
            "y": 0.5,
            "cam_x": 0.5,
            "cam_y": 0.5,
            "inside": False,
            "active": False,
            "gesture": "none",
            "confidence": 0.0,
            "pinch_ratio": None,
            "area_px": 0.0,
            "fps": 0.0,
            "camera_connected": True,
            "camera_error": None,
            "aruco": {
                "scanning": False,
                "detected_ids": [],
                "progress": 0.0,
                "calibrated": self.calibrator.data.calibrated,
            },
        }
        self._packet_seq: int = 0
        self._apply_camera_settings()

    def _apply_camera_settings(self) -> None:
        s = self.settings
        self.camera.configure(
            camera_type=s.camera_type,
            camera_index=s.camera_index,
            camera_url=s.camera_url,
            width=s.camera_width,
            height=s.camera_height,
            flip_horizontal=s.flip_horizontal,
            flip_vertical=s.flip_vertical,
        )
        self.camera.set_demo_aruco_mode(self._aruco_scanning, margin=self.calibrator.data.aruco_margin)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, name="BoardVisionLoop", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        self.os_mouse.release_all()
        self.camera.release()
        self.hand_tracker.close()

    def update_settings(self, updates: dict[str, Any]) -> BoardSettings:
        with self._lock:
            merged = self.settings.model_dump()
            merged.update(updates)
            new_settings = BoardSettings.model_validate(merged)
            self.settings = new_settings
            self._settings_repo.save(new_settings)

            self.smoother.update_params(
                min_cutoff=new_settings.smoothing_min_cutoff,
                beta=new_settings.smoothing_beta,
            )
            self._apply_camera_settings()

            if new_settings.app_mode != "os_mouse" or not new_settings.os_mouse_enabled:
                self.os_mouse.release_all()

            return new_settings

    def apply_color_preset(self, preset_key: str) -> BoardSettings:
        if preset_key not in COLOR_PRESETS:
            raise KeyError(f"Preset desconocido: {preset_key}")
        preset = COLOR_PRESETS[preset_key].model_copy()
        return self.update_settings({"color_preset": preset_key, "color_range": preset.model_dump()})

    def sample_color_at(self, x_norm: float, y_norm: float) -> HSVColorRange:
        with self._lock:
            frame = None if self._latest_raw_frame is None else self._frame_encoder.copy_frame(self._latest_raw_frame)
        if frame is None:
            raise RuntimeError("No hay imagen de cámara disponible para muestrear color")
        sampled = self.color_tracker.sample_hsv_at(frame, x_norm, y_norm)
        self.update_settings({"color_preset": "custom", "color_range": sampled.model_dump()})
        return sampled

    def start_aruco_calibration(self, margin: float | None = None) -> CalibrationData:
        with self._lock:
            if margin is not None:
                self.calibrator.data.aruco_margin = _clamp(margin, 0.01, 0.25)
            self._aruco_scanning = True
            self._aruco_detected_ids = []
            self._aruco_samples = []
            self.camera.set_demo_aruco_mode(True, margin=self.calibrator.data.aruco_margin)
            self.os_mouse.release_all()
            return self.calibrator.data

    def stop_aruco_calibration(self) -> CalibrationData:
        with self._lock:
            self._aruco_scanning = False
            self._aruco_samples = []
            self.camera.set_demo_aruco_mode(False)
            return self.calibrator.data

    def set_manual_calibration(self, corners_norm: list[list[float]]) -> CalibrationData:
        with self._lock:
            self._aruco_scanning = False
            self.camera.set_demo_aruco_mode(False)
            cal = self.calibrator.set_manual_corners(corners_norm)
            self._calibration_repo.save(cal)
            self.smoother.reset()
            return cal

    def reset_calibration(self) -> CalibrationData:
        with self._lock:
            self._aruco_scanning = False
            self.camera.set_demo_aruco_mode(False)
            cal = self.calibrator.reset()
            self._calibration_repo.save(cal)
            self.smoother.reset()
            return cal

    def set_demo_pointer(
        self,
        x: float | None = None,
        y: float | None = None,
        visible: bool | None = None,
        drawing: bool | None = None,
        auto_animate: bool | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            return self.camera.set_demo_pointer(
                x=x,
                y=y,
                visible=visible,
                drawing=drawing,
                auto_animate=auto_animate,
            )

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            return {
                "settings": self.settings.model_dump(),
                "calibration": self.calibrator.data.model_dump(),
                "color_presets": {k: v.model_dump() for k, v in COLOR_PRESETS.items()},
                "os_mouse": self.os_mouse.get_status(),
                "camera": {
                    "type": self.camera.camera_type,
                    "connected": self.camera.is_connected,
                    "error": self.camera.last_error,
                    "demo": self.camera.get_demo_state(),
                },
                "hand_tracker_error": self.hand_tracker.init_error,
                "aruco_scanning": self._aruco_scanning,
            }

    def get_local_cameras(self) -> list[dict[str, Any]]:
        active_idx: int | None = None
        results: list[dict[str, Any]] = []
        with self._lock:
            if self.camera.camera_type == "usb" and self.camera.is_connected:
                active_idx = self.camera.camera_index
                dims = ""
                shape = self._frame_encoder.frame_dimensions(self._latest_raw_frame)
                if shape is not None:
                    dims = f" ({shape[0]}x{shape[1]})"
                results.append(
                    {
                        "index": active_idx,
                        "name": f"Cámara #{active_idx}{dims} (activa)",
                        "available": True,
                    }
                )
        for c in self.camera.enumerate_local(skip_index=active_idx):
            results.append({"index": c.index, "name": c.name, "available": c.available})
        results.sort(key=lambda item: item["index"])
        return results

    def refresh_monitors(self) -> dict[str, Any]:
        self.os_mouse.refresh_monitors()
        return self.os_mouse.get_status()

    def get_aruco_marker_png(self, marker_id: int) -> bytes:
        return self.calibrator.generate_marker_png(marker_id, size_px=360)

    def get_latest_packet(self) -> tuple[int, dict[str, Any]]:
        with self._lock:
            return self._packet_seq, dict(self._latest_packet)

    def get_latest_jpeg(self) -> bytes | None:
        with self._lock:
            return self._latest_jpeg

    def _run_trackers(
        self,
        frame: Any,
        preview: Any,
        settings: BoardSettings,
        timestamp_ms: int,
    ) -> TrackResult:
        mode = settings.tracking_mode
        if mode == "color":
            return self.color_tracker.process(
                frame,
                color_range=settings.color_range,
                min_area=settings.color_min_area,
                max_area=settings.color_max_area,
                draws_automatically=settings.color_draws_automatically,
                draw_debug=preview,
            )

        if mode == "hand":
            return self.hand_tracker.process(
                frame,
                timestamp_ms=timestamp_ms,
                write_gesture=settings.hand_write_gesture,
                pinch_threshold=settings.pinch_threshold,
                pinch_hysteresis=settings.pinch_release_hysteresis,
                open_palm_erases=settings.open_palm_erases,
                draw_debug=preview,
            )

        color_res = self.color_tracker.process(
            frame,
            color_range=settings.color_range,
            min_area=settings.color_min_area,
            max_area=settings.color_max_area,
            draws_automatically=settings.color_draws_automatically,
            draw_debug=preview,
        )
        if color_res.detected:
            return color_res
        return self.hand_tracker.process(
            frame,
            timestamp_ms=timestamp_ms,
            write_gesture=settings.hand_write_gesture,
            pinch_threshold=settings.pinch_threshold,
            pinch_hysteresis=settings.pinch_release_hysteresis,
            open_palm_erases=settings.open_palm_erases,
            draw_debug=preview,
        )

    def process_single_frame(self, now: float | None = None, fps_smooth: float = 30.0) -> dict[str, Any]:
        """Execute one deterministic capture -> calibrate/track -> smooth -> OS control step."""
        loop_start = time.monotonic() if now is None else now
        with self._lock:
            settings = self.settings
            scanning_aruco = self._aruco_scanning

        ok, frame = self.camera.read()
        if not ok or frame is None:
            msg = self.camera.last_error or "Esperando cámara..."
            jpeg = self._frame_encoder.encode_placeholder_jpeg(msg)
            packet = {
                "type": "tracking",
                "detected": False,
                "source": "none",
                "x": 0.5,
                "y": 0.5,
                "cam_x": 0.5,
                "cam_y": 0.5,
                "inside": False,
                "active": False,
                "gesture": "none",
                "confidence": 0.0,
                "pinch_ratio": None,
                "area_px": 0.0,
                "fps": round(fps_smooth, 1),
                "camera_connected": False,
                "camera_error": self.camera.last_error,
                "aruco": {
                    "scanning": scanning_aruco,
                    "detected_ids": [],
                    "progress": 0.0,
                    "calibrated": self.calibrator.data.calibrated,
                },
            }
            with self._lock:
                if jpeg is not None:
                    self._latest_jpeg = jpeg
                self._latest_packet = packet
                self._packet_seq += 1
            self.os_mouse.release_all()
            return packet

        preview = self._frame_encoder.copy_frame(frame)
        aruco_progress = 0.0
        aruco_detected_ids: list[int] = []
        aruco_just_completed = False

        if scanning_aruco:
            res = self.calibrator.detect_aruco(frame)
            aruco_detected_ids = res.detected_ids
            self.calibrator.draw_aruco_markers(preview, res.marker_corners_px)

            with self._lock:
                self._aruco_detected_ids = aruco_detected_ids
                if res.all_found and res.board_corners_norm is not None:
                    self._aruco_samples.append(res.board_corners_norm)
                    aruco_progress = min(1.0, len(self._aruco_samples) / self.ARUCO_SAMPLES_REQUIRED)
                    if len(self._aruco_samples) >= self.ARUCO_SAMPLES_REQUIRED:
                        avg_corners = _median_corners(self._aruco_samples)
                        cal = self.calibrator.apply_aruco_corners(avg_corners)
                        self._calibration_repo.save(cal)
                        self.smoother.reset()
                        self._aruco_scanning = False
                        self._aruco_samples = []
                        self.camera.set_demo_aruco_mode(False)
                        aruco_just_completed = True
                else:
                    if self._aruco_samples:
                        self._aruco_samples.pop(0)
                    aruco_progress = min(1.0, len(self._aruco_samples) / self.ARUCO_SAMPLES_REQUIRED)

            track = TrackResult()
            u, v, inside = 0.5, 0.5, False
        else:
            timestamp_ms = int(loop_start * 1000)
            track = self._run_trackers(frame, preview, settings, timestamp_ms)
            if track.detected:
                raw_u, raw_v, inside = self.calibrator.camera_to_board(track.cam_x, track.cam_y)
                u, v = self.smoother.filter(raw_u, raw_v, loop_start)
                u = _clamp(u, 0.0, 1.0)
                v = _clamp(v, 0.0, 1.0)
            else:
                self.smoother.reset()
                u, v, inside = 0.5, 0.5, False

            demo_state = self.camera.get_demo_state()
            if settings.camera_type == "demo" and track.source == "color" and not demo_state.get("auto_animate"):
                track.active = bool(demo_state.get("drawing", False))
                track.gesture = "draw" if track.active else "hover"

            if settings.app_mode == "os_mouse" and settings.os_mouse_enabled:
                self.os_mouse.update(
                    u=u,
                    v=v,
                    detected=track.detected,
                    inside_board=inside,
                    active=track.active,
                    gesture=track.gesture,
                    target_monitor=settings.target_monitor,
                )
            else:
                self.os_mouse.release_all()

        self.calibrator.draw_overlay(preview)
        jpeg = self._frame_encoder.encode_preview_jpeg(preview, max_width=720, quality=72)

        packet = {
            "type": "tracking",
            "detected": track.detected,
            "source": track.source,
            "x": round(u, 5),
            "y": round(v, 5),
            "cam_x": round(track.cam_x, 5),
            "cam_y": round(track.cam_y, 5),
            "inside": inside,
            "active": track.active and inside,
            "gesture": track.gesture,
            "confidence": round(track.confidence, 3),
            "pinch_ratio": track.pinch_ratio,
            "area_px": track.area_px,
            "fps": round(fps_smooth, 1),
            "camera_connected": self.camera.is_connected,
            "camera_error": self.camera.last_error,
            "aruco": {
                "scanning": self._aruco_scanning,
                "detected_ids": aruco_detected_ids,
                "progress": round(aruco_progress, 2),
                "completed": aruco_just_completed,
                "calibrated": self.calibrator.data.calibrated,
                "corners_norm": self.calibrator.data.corners_norm,
            },
        }

        with self._lock:
            self._latest_raw_frame = frame
            if jpeg is not None:
                self._latest_jpeg = jpeg
            self._latest_packet = packet
            self._packet_seq += 1

        return packet

    def _loop(self) -> None:
        fps_smooth = 0.0
        prev_t = time.monotonic()
        target_interval = 1.0 / 35.0

        while not self._stop_event.is_set():
            loop_start = time.monotonic()
            dt = max(loop_start - prev_t, 1e-4)
            prev_t = loop_start
            fps_smooth = fps_smooth * 0.85 + (1.0 / dt) * 0.15

            pkt = self.process_single_frame(now=loop_start, fps_smooth=fps_smooth)
            if not pkt.get("camera_connected"):
                time.sleep(0.15)
                continue

            elapsed = time.monotonic() - loop_start
            sleep_for = target_interval - elapsed
            if sleep_for > 0:
                time.sleep(sleep_for)
