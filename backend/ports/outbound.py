"""Outbound (driven) ports isolating the application core from OpenCV, MediaPipe, pynput, and disk I/O."""

from __future__ import annotations

from typing import Any, Protocol

from backend.domain.models import (
    ArucoDetectionResult,
    BoardSettings,
    CalibrationData,
    CameraInfo,
    HSVColorRange,
    MonitorInfo,
    TrackResult,
)


class SettingsRepositoryPort(Protocol):
    def load(self) -> BoardSettings: ...
    def save(self, settings: BoardSettings) -> None: ...


class CalibrationRepositoryPort(Protocol):
    def load(self) -> CalibrationData: ...
    def save(self, calibration: CalibrationData) -> None: ...


class CameraPort(Protocol):
    camera_type: str
    camera_index: int
    is_connected: bool
    last_error: str | None

    def configure(
        self,
        camera_type: str,
        camera_index: int = 0,
        camera_url: str = "",
        width: int = 1280,
        height: int = 720,
        flip_horizontal: bool = False,
        flip_vertical: bool = False,
    ) -> None: ...
    def read(self) -> tuple[bool, Any | None]: ...
    def release(self) -> None: ...
    def enumerate_local(self, skip_index: int | None = None) -> list[CameraInfo]: ...
    def set_demo_aruco_mode(self, enabled: bool, margin: float | None = None) -> None: ...
    def set_demo_pointer(
        self,
        x: float | None = None,
        y: float | None = None,
        visible: bool | None = None,
        drawing: bool | None = None,
        auto_animate: bool | None = None,
    ) -> dict[str, Any]: ...
    def get_demo_state(self) -> dict[str, Any]: ...


class CalibratorPort(Protocol):
    data: CalibrationData

    def set_manual_corners(self, corners_norm: list[list[float]]) -> CalibrationData: ...
    def reset(self) -> CalibrationData: ...
    def detect_aruco(self, frame: Any, margin: float | None = None) -> ArucoDetectionResult: ...
    def apply_aruco_corners(
        self, board_corners_norm: list[list[float]], margin: float | None = None
    ) -> CalibrationData: ...
    def camera_to_board(self, cam_x_norm: float, cam_y_norm: float) -> tuple[float, float, bool]: ...
    def draw_overlay(self, frame: Any) -> Any: ...
    def draw_aruco_markers(self, frame: Any, marker_corners_px: dict[int, Any]) -> Any: ...
    def generate_marker_png(self, marker_id: int, size_px: int = 360) -> bytes: ...


class HandTrackerPort(Protocol):
    @property
    def init_error(self) -> str | None: ...
    def process(
        self,
        frame: Any,
        timestamp_ms: int,
        write_gesture: str = "index_finger",
        pinch_threshold: float = 0.34,
        pinch_hysteresis: float = 0.07,
        open_palm_erases: bool = True,
        draw_debug: Any | None = None,
    ) -> TrackResult: ...
    def close(self) -> None: ...


class ColorTrackerPort(Protocol):
    def process(
        self,
        frame: Any,
        color_range: HSVColorRange,
        min_area: int = 120,
        max_area: int = 80000,
        draws_automatically: bool = True,
        draw_debug: Any | None = None,
    ) -> TrackResult: ...
    def sample_hsv_at(self, frame: Any, x_norm: float, y_norm: float) -> HSVColorRange: ...


class PointerSmootherPort(Protocol):
    def reset(self) -> None: ...
    def update_params(self, min_cutoff: float, beta: float) -> None: ...
    def filter(self, x: float, y: float, timestamp: float) -> tuple[float, float]: ...


class OSMousePort(Protocol):
    def refresh_monitors(self) -> list[MonitorInfo]: ...
    def get_status(self) -> dict[str, Any]: ...
    def release_all(self) -> None: ...
    def update(
        self,
        u: float,
        v: float,
        detected: bool,
        inside_board: bool,
        active: bool,
        gesture: str,
        target_monitor: int = 0,
    ) -> None: ...


class FrameEncoderPort(Protocol):
    def encode_preview_jpeg(self, frame: Any, max_width: int = 720, quality: int = 72) -> bytes | None: ...
    def encode_placeholder_jpeg(self, message: str) -> bytes | None: ...
    def copy_frame(self, frame: Any) -> Any: ...
    def frame_dimensions(self, frame: Any) -> tuple[int, int] | None: ...
