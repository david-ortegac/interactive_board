"""Pure domain entities and value objects for Interactive Board (no I/O or CV imports)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field


class HSVColorRange(BaseModel):
    """HSV color bounds for marker/object tracking (H 0-179, S/V 0-255)."""

    name: str = "Verde neón"
    h_min: int = Field(default=38, ge=0, le=179)
    s_min: int = Field(default=110, ge=0, le=255)
    v_min: int = Field(default=90, ge=0, le=255)
    h_max: int = Field(default=85, ge=0, le=179)
    s_max: int = Field(default=255, ge=0, le=255)
    v_max: int = Field(default=255, ge=0, le=255)
    h_min2: int | None = Field(default=None, ge=0, le=179)
    h_max2: int | None = Field(default=None, ge=0, le=179)


COLOR_PRESETS: dict[str, HSVColorRange] = {
    "neon_green": HSVColorRange(
        name="Verde neón",
        h_min=38, s_min=110, v_min=90,
        h_max=85, s_max=255, v_max=255,
    ),
    "magenta": HSVColorRange(
        name="Magenta / Fucsia",
        h_min=140, s_min=100, v_min=90,
        h_max=172, s_max=255, v_max=255,
    ),
    "orange": HSVColorRange(
        name="Naranja brillante",
        h_min=8, s_min=130, v_min=120,
        h_max=26, s_max=255, v_max=255,
    ),
    "cyan": HSVColorRange(
        name="Cian / Azul claro",
        h_min=86, s_min=110, v_min=100,
        h_max=115, s_max=255, v_max=255,
    ),
    "red_laser": HSVColorRange(
        name="Rojo / Puntero láser",
        h_min=0, s_min=130, v_min=140,
        h_max=10, s_max=255, v_max=255,
        h_min2=170, h_max2=179,
    ),
}


class BoardSettings(BaseModel):
    """Runtime user settings value object."""

    camera_type: Literal["demo", "usb", "ip"] = "demo"
    camera_index: int = Field(default=0, ge=0, le=16)
    camera_url: str = ""
    camera_width: int = Field(default=1280, ge=320, le=1920)
    camera_height: int = Field(default=720, ge=240, le=1080)
    flip_horizontal: bool = False
    flip_vertical: bool = False

    app_mode: Literal["whiteboard", "os_mouse"] = "whiteboard"
    tracking_mode: Literal["hand", "color", "hybrid"] = "color"

    hand_write_gesture: Literal["index_finger", "pinch"] = "index_finger"
    pinch_threshold: float = Field(default=0.34, ge=0.12, le=0.75)
    pinch_release_hysteresis: float = Field(default=0.07, ge=0.01, le=0.25)
    hand_min_confidence: float = Field(default=0.45, ge=0.1, le=0.95)
    open_palm_erases: bool = True

    color_preset: str = "neon_green"
    color_range: HSVColorRange = Field(default_factory=lambda: COLOR_PRESETS["neon_green"].model_copy())
    color_min_area: int = Field(default=120, ge=15, le=50000)
    color_max_area: int = Field(default=80000, ge=500, le=500000)
    color_draws_automatically: bool = True

    smoothing_min_cutoff: float = Field(default=1.4, ge=0.1, le=10.0)
    smoothing_beta: float = Field(default=0.08, ge=0.0, le=2.0)

    os_mouse_enabled: bool = False
    target_monitor: int = Field(default=0, ge=0, le=16)


class CalibrationData(BaseModel):
    """4-point perspective calibration in normalized camera coordinates (0..1)."""

    corners_norm: list[list[float]] = Field(
        default_factory=lambda: [[0.1, 0.1], [0.9, 0.1], [0.9, 0.9], [0.1, 0.9]]
    )
    calibrated: bool = False
    method: Literal["none", "aruco", "manual"] = "none"
    aruco_margin: float = Field(default=0.04, ge=0.01, le=0.25)


@dataclass
class TrackResult:
    """Pointer detection result in normalized camera coordinates (0..1)."""

    detected: bool = False
    source: Literal["none", "hand", "color"] = "none"
    cam_x: float = 0.5
    cam_y: float = 0.5
    active: bool = False
    gesture: Literal["none", "hover", "draw", "erase", "secondary"] = "none"
    confidence: float = 0.0
    pinch_ratio: float | None = None
    area_px: float = 0.0


@dataclass
class ArucoDetectionResult:
    """Result of scanning a frame for projected ArUco corner markers."""

    detected_ids: list[int] = field(default_factory=list)
    marker_corners_px: dict[int, Any] = field(default_factory=dict)
    outer_points_norm: dict[int, tuple[float, float]] = field(default_factory=dict)
    all_found: bool = False
    board_corners_norm: list[list[float]] | None = None


@dataclass
class CameraInfo:
    index: int
    name: str
    available: bool


@dataclass
class MonitorInfo:
    index: int
    name: str
    x: int
    y: int
    width: int
    height: int
    is_primary: bool
